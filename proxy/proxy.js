export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname === "/health") return Response.json({ ok: true, hosts: (env.TARGET_HOSTS || "").split(",") });

    // /<host>[:port]/<path> -> proxy ke host tersebut, hanya jika host ada di allowlist
    const m = url.pathname.match(/^\/([a-z0-9.-]+(?::\d+)?)(\/.*)?$/i);
    if (!m) return new Response("use /<host>/<path>", { status: 400 });

    const host = m[1].toLowerCase();
    const allowed = (env.TARGET_HOSTS || "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
    if (!allowed.includes(host)) {
      return new Response("host not allowed", { status: 403 });
    }

    const path = m[2] || "/";
    const target = new URL(path, `https://${host}`);
    if (target.host !== host) return new Response("host not allowed", { status: 403 }); // path //lain.com jangan lolos
    for (const [k, v] of url.searchParams) target.searchParams.append(k, v);

    const headers = new Headers();
    const pass = ["content-type", "content-length", "etag", "last-modified", "cache-control", "accept-ranges"];
    for (const h of pass) {
      const v = request.headers.get(h);
      if (v) headers.set(h, v);
    }

    // m3u8 butuh cookie/Referer untuk beberapa host
    const cookie = request.headers.get("cookie");
    if (cookie) headers.set("cookie", cookie);
    headers.set("referer", `https://${host}/`);
    headers.set("user-agent", request.headers.get("user-agent") || "Mozilla/5.0");

    try {
      const upstream = await fetch(target.toString(), { method: "GET", headers, redirect: "follow" });
      const respHeaders = new Headers();
      const keep = ["content-type", "cache-control", "content-length", "etag", "last-modified", "accept-ranges", "access-control-allow-origin"];
      for (const h of keep) {
        const v = upstream.headers.get(h);
        if (v) respHeaders.set(h, h === "access-control-allow-origin" ? "*" : v);
      }
      respHeaders.set("access-control-allow-origin", "*");
      respHeaders.set("cache-control", "no-store");
      return new Response(upstream.body, { status: upstream.status, headers: respHeaders });
    } catch (e) {
      return new Response("upstream error: " + e, { status: 502 });
    }
  },
};
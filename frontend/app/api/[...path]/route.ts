import { apiToken, hasBadSegment, rejectReason, upstreamUrl } from '@/lib/proxy';

export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';

const FORWARD = ['range', 'content-type', 'accept', 'last-event-id'];
const DROP = ['content-encoding', 'transfer-encoding', 'connection', 'keep-alive'];

async function proxy(req: Request, { params }: { params: { path: string[] } }): Promise<Response> {
  const reason = rejectReason(req);
  if (reason) return Response.json({ error: 'Forbidden', detail: reason }, { status: 403 });
  if (hasBadSegment(params.path)) return Response.json({ error: 'BadRequest', detail: 'invalid path segment' }, { status: 400 });
  const url = upstreamUrl(params.path, new URL(req.url).search);
  if (!url) return Response.json({ error: 'NotFound', detail: 'unknown route' }, { status: 404 });

  const headers = new Headers({ Authorization: `Bearer ${apiToken()}` });
  for (const h of FORWARD) {
    const v = req.headers.get(h);
    if (v) headers.set(h, v);
  }
  const hasBody = req.method !== 'GET' && req.method !== 'HEAD' && req.body !== null;

  let upstream: Response;
  try {
    upstream = await fetch(url, {
      method: req.method,
      headers,
      body: hasBody ? req.body : undefined,
      // streams multipart uploads through instead of buffering them
      ...(hasBody ? { duplex: 'half' } : {}),
      cache: 'no-store',
      signal: req.signal,
    } as RequestInit);
  } catch (e) {
    return Response.json({ error: 'BadGateway', detail: `backend unreachable: ${(e as Error).message}` }, { status: 502 });
  }

  const out = new Headers(upstream.headers);
  // fetch already decoded the body, so the encoding and its length no longer apply
  if (out.has('content-encoding')) out.delete('content-length');
  for (const h of DROP) out.delete(h);
  return new Response(upstream.body, { status: upstream.status, headers: out });
}

export { proxy as GET, proxy as POST, proxy as DELETE };

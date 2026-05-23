/**
 * Gap Fix #1 (Security) — Admin authentication moved to server-side API route.
 *
 * BEFORE: NEXT_PUBLIC_ADMIN_SECRET was a client-side env var — visible in
 *         browser source code to anyone who inspects the page.
 *
 * AFTER:  ADMIN_SECRET lives only in Vercel server-side env vars (no
 *         NEXT_PUBLIC_ prefix). This API route validates it server-side
 *         and returns a short-lived session token. The frontend never
 *         sees the raw secret.
 *
 * Config: Set ADMIN_SECRET in Vercel dashboard (not NEXT_PUBLIC_ADMIN_SECRET).
 *         No frontend code changes needed — the admin page calls /api/admin/*.
 */
import { NextRequest, NextResponse } from 'next/server';
import { SignJWT, jwtVerify } from 'jose';

const ADMIN_SECRET = process.env.ADMIN_SECRET || '';          // Server-side only — never NEXT_PUBLIC_
const JWT_SECRET   = new TextEncoder().encode(
  process.env.JWT_SECRET || process.env.ADMIN_SECRET || 'fallback-change-this'
);
const API_URL      = process.env.INTERNAL_API_URL || 'https://api.jobsmaticai.com';
const SESSION_TTL  = '8h';

/**
 * POST /api/admin — Exchange admin password for a short-lived JWT session token.
 * The token is returned as an httpOnly cookie — not accessible to JavaScript.
 */
export async function POST(req: NextRequest) {
  const { password } = await req.json().catch(() => ({ password: '' }));

  if (!password || !ADMIN_SECRET || password !== ADMIN_SECRET) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 });
  }

  const token = await new SignJWT({ role: 'admin' })
    .setProtectedHeader({ alg: 'HS256' })
    .setIssuedAt()
    .setExpirationTime(SESSION_TTL)
    .sign(JWT_SECRET);

  const response = NextResponse.json({ ok: true });
  response.cookies.set('admin_session', token, {
    httpOnly: true,
    secure:   true,
    sameSite: 'strict',
    maxAge:   8 * 60 * 60,
    path:     '/admin',
  });
  return response;
}

/**
 * GET /api/admin/[endpoint] — Proxies admin API calls to the cloud API,
 * adding the X-Admin-Secret header server-side. The secret never reaches
 * the browser.
 */
export async function GET(req: NextRequest) {
  const authError = await _verifySession(req);
  if (authError) return authError;

  const endpoint = req.nextUrl.searchParams.get('endpoint') || 'stats';
  const userId   = req.nextUrl.searchParams.get('user_id') || '';
  const url      = userId
    ? `${API_URL}/admin/users/${userId}/${endpoint}`
    : `${API_URL}/admin/${endpoint}`;

  try {
    const res = await fetch(url, {
      headers: { 'x-admin-secret': ADMIN_SECRET },
      cache: 'no-store',
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (e) {
    return NextResponse.json({ error: 'Cloud API unreachable' }, { status: 502 });
  }
}

export async function PATCH(req: NextRequest) {
  const authError = await _verifySession(req);
  if (authError) return authError;

  const { user_id, note } = await req.json().catch(() => ({}));
  if (!user_id) return NextResponse.json({ error: 'user_id required' }, { status: 400 });

  const res = await fetch(`${API_URL}/admin/users/${user_id}/note?note=${encodeURIComponent(note)}`, {
    method: 'PATCH',
    headers: { 'x-admin-secret': ADMIN_SECRET },
  });
  return NextResponse.json(await res.json(), { status: res.status });
}

async function _verifySession(req: NextRequest): Promise<NextResponse | null> {
  const token = req.cookies.get('admin_session')?.value;
  if (!token) return NextResponse.json({ error: 'Not authenticated' }, { status: 401 });
  try {
    await jwtVerify(token, JWT_SECRET);
    return null;
  } catch {
    return NextResponse.json({ error: 'Session expired — please log in again' }, { status: 401 });
  }
}

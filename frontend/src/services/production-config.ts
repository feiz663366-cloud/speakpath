/** Validate the API origin before emitting a WeChat production bundle. */
export function validateProductionApiBase(value: string): void {
  let parsed: URL
  try {
    parsed = new URL(value.trim())
  } catch {
    throw new Error('Production build blocked: set VITE_API_BASE_URL to the production HTTPS API URL in .env.production.')
  }

  const hostname = parsed.hostname.replace(/^\[|\]$/g, '').toLowerCase()
  const localHost = hostname === 'localhost' || hostname.endsWith('.localhost')
  const privateIp = /^10\.|^192\.168\.|^172\.(1[6-9]|2\d|3[01])\./.test(hostname)
  const placeholderHost = /(^|\.)(example\.(com|net|org)|your-domain|invalid|test)(\.|$)/i.test(hostname)
  if (
    parsed.protocol !== 'https:' || localHost || privateIp || placeholderHost ||
    isIpAddress(hostname) || !hostname.includes('.') ||
    !parsed.pathname.replace(/\/$/, '').endsWith('/api/v1')
  ) {
    throw new Error('Production build blocked: VITE_API_BASE_URL must use a public HTTPS domain and end in /api/v1.')
  }
}

function isIpAddress(hostname: string): boolean {
  return /^\d+(\.\d+){3}$/.test(hostname) || hostname.includes(':')
}

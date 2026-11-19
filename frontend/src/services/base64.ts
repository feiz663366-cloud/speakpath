/**
 * ArrayBuffer → base64。
 *
 * 为什么不直接用 btoa：微信小程序运行环境里**没有 btoa / atob**，
 * 而录音切片上传和实时通话都要把裸 PCM 编码成 base64 塞进 JSON。
 * 所以这里是纯 JS 实现，H5 与小程序共用同一份，结果与标准实现逐字节一致。
 */

const B64_CHARS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'

export function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer)
  const length = bytes.length
  const out: string[] = []
  let i = 0
  for (; i + 2 < length; i += 3) {
    const n = (bytes[i] << 16) | (bytes[i + 1] << 8) | bytes[i + 2]
    out.push(
      B64_CHARS[(n >> 18) & 63] + B64_CHARS[(n >> 12) & 63] + B64_CHARS[(n >> 6) & 63] + B64_CHARS[n & 63],
    )
  }
  const rest = length - i
  if (rest === 1) {
    const n = bytes[i] << 16
    out.push(B64_CHARS[(n >> 18) & 63] + B64_CHARS[(n >> 12) & 63] + '==')
  } else if (rest === 2) {
    const n = (bytes[i] << 16) | (bytes[i + 1] << 8)
    out.push(B64_CHARS[(n >> 18) & 63] + B64_CHARS[(n >> 12) & 63] + B64_CHARS[(n >> 6) & 63] + '=')
  }
  return out.join('')
}

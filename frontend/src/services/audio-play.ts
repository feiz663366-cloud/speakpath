/**
 * 把远端音频地址换成"播放器能直接播的地址"。
 *
 * 为什么要多这一步：
 * - 小程序端 `InnerAudioContext` 播放**网络地址**走的是媒体通道，域名校验行为
 *   随基础库版本有差异，线上容易莫名播不出来；
 * - 而 `uni.downloadFile` 的域名白名单规则是确定的（配了 downloadFile 合法域名就一定行）。
 *
 * 所以小程序端先下到本地临时文件再播；下载失败则退回直接播网络地址，不阻塞功能。
 * H5 端保持直接播放，少一次无意义的下载。
 */

import { isMiniProgram } from './platform'

export function resolvePlayableAudio(url: string): Promise<string> {
  if (!url) return Promise.resolve('')
  if (!isMiniProgram()) return Promise.resolve(url)

  return new Promise<string>((resolve) => {
    try {
      uni.downloadFile({
        url,
        timeout: 30000,
        success: (res) => {
          const filePath = (res as { tempFilePath?: string }).tempFilePath
          if (res.statusCode >= 200 && res.statusCode < 300 && filePath) {
            resolve(filePath)
            return
          }
          resolve(url)
        },
        fail: () => resolve(url),
      })
    } catch {
      resolve(url)
    }
  })
}

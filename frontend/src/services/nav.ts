/**
 * 页面跳转的统一收口。
 *
 * 为什么需要：`uni.navigateBack()` 在页面栈只有一层时会**静默失败**——
 * 不报错、不跳转、界面上什么都不发生。用户看到的就是「按钮点了没反应」。
 * 从报告页（redirectTo 进来的）、题库、分享链接直接进入的页面，
 * 栈深度经常就是 1，于是「返回」变成死键。
 *
 * 所有「返回」类操作一律走这里，保证一定有一条出路。
 */

export const HOME_PAGE = '/pages/index/index'

/** 无条件回首页。用于「先回首页」「完成」「返回」这类明确语义的按钮。 */
export function goHome(): void {
  uni.reLaunch({ url: HOME_PAGE })
}

/**
 * 能退就退一层，退不了就回首页。
 * 适用于导航栏左上角 ‹ 这种「回到上一页」语义。
 */
export function goBackOrHome(): void {
  const pages = getCurrentPages()
  if (pages.length > 1) {
    uni.navigateBack({
      fail: () => goHome(),
    })
    return
  }
  goHome()
}

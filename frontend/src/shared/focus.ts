/**
 * 先把带 scroll-margin-top 的面板容器滚到吸顶顶栏下方，再把焦点交给容器内的目标元素。
 * 浏览器的聚焦滚动只判断目标元素在不在视口内：元素已在视口内但被吸顶顶栏盖住时不滚动，
 * 而 scroll-margin-top 加在面板容器上、目标元素上没有，所以滚动交给容器（scrollIntoView 会应用它），
 * 聚焦用 preventScroll 接住，避免聚焦自己再触发一次按目标元素对齐的滚动。
 */
export function revealThenFocus(container: HTMLElement, target: HTMLElement): void {
  container.scrollIntoView({ block: 'start' })
  target.focus({ preventScroll: true })
}

/**
 * 把焦点交给带 scroll-margin-top 的列表容器（表格），并让它的上沿露在吸顶顶栏下方：
 * 容器上沿高于顶栏下沿、或整个容器还在视口外时，先按 scroll-margin-top 把它滚回顶栏下方，再不滚动地聚焦；
 * 上沿已经在顶栏下方时不动滚动位置。
 * 不交给浏览器自己的聚焦滚动：上沿被吸顶顶栏盖住的元素仍在视口内，浏览器不滚；持续集成的 Linux Chromium 上
 * 聚焦滚动又不按 scroll-margin-top 留间距，表格上沿贴到视口顶端、被顶栏盖住。
 */
export function focusBelowTopbar(container: HTMLElement): void {
  const topbar = document.querySelector('.topbar')?.getBoundingClientRect()
  const top = container.getBoundingClientRect().top
  if ((topbar && top < topbar.bottom) || top >= window.innerHeight) container.scrollIntoView({ block: 'start' })
  container.focus({ preventScroll: true })
}

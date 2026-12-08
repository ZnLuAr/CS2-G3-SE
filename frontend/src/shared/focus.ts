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

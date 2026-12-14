import { createApplication } from './app/createApplication'
// 数字字体随包分发（SIL OFL 1.1），只加载拉丁子集：数字、编号、时间都用它；中文自动回退到系统中文字体。
import '@fontsource/barlow-condensed/latin-600.css'
import '@fontsource/barlow-condensed/latin-700.css'
import './app/styles.css'

const { app, router } = createApplication()
await router.isReady()
app.mount('#app')

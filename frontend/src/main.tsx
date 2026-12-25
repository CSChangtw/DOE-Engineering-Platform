import React from 'react'
import { createRoot } from 'react-dom/client'
import './style.css'

function App() {
  return <main>
    <header><p className="eyebrow">ENGINEERING MATERIALS · DOE</p><h1>實驗設計與統計分析平台</h1><p>SRS V1.2｜第一階段專案骨架</p></header>
    <section><h2>平台模組</h2><div className="grid">
      {['專案管理','因子與水準','DOE 設計','試驗紀錄','統計分析','模型最佳化','Agent 助理','報告中心'].map(x => <article key={x}>{x}<small>規劃中</small></article>)}
    </div></section>
    <footer>目前為初始化介面；尚未啟用正式 DOE 計算功能。</footer>
  </main>
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>)

import { useMemo, useState } from "react";

type ThemeKey = "care" | "command" | "immersive";
type TimeKey = "day" | "night";

const themes: Record<ThemeKey, { name: string; subtitle: string; use: string; colors: string[] }> = {
  care: { name: "Calm Care", subtitle: "溫暖照護", use: "長照、醫院、家屬、遠距醫療", colors: ["#1769AA", "#159A9C", "#EAF4FB", "#D94B50"] },
  command: { name: "Ocean Command", subtitle: "空間指揮", use: "園區、工廠、民防、設備管理", colors: ["#071D33", "#1689D8", "#22C7D6", "#F0A52B"] },
  immersive: { name: "Spatial Night", subtitle: "沉浸探索", use: "3D、VR、導覽、空中與海下導航", colors: ["#08152B", "#39A9FF", "#7669F2", "#F4BC51"] },
};

const scenes = ["長照中心", "醫院", "工廠", "高科技園區", "社區住宅", "民防地圖", "台北101示範"];
const navModes = ["室內", "路上", "海上", "空中", "海下", "VR"];

export function UIShowcaseBoard() {
  const [theme, setTheme] = useState<ThemeKey>("care");
  const [time, setTime] = useState<TimeKey>("day");
  const [scene, setScene] = useState("長照中心");
  const [navMode, setNavMode] = useState("室內");
  const selected = themes[theme];
  const style = useMemo(() => ({ "--showcase-accent": selected.colors[1], "--showcase-deep": selected.colors[0], "--showcase-warm": selected.colors[3] } as React.CSSProperties), [selected]);

  return <main className={`showcase-board theme-${theme} time-${time}`} style={style}>
    <header className="showcase-header"><div><p className="showcase-kicker">LOCATION PLATFORM · UI SHOWCASE</p><h1>多主題定位平台展示板</h1><p>先看方向，再決定正式施工；目前資料全部是示範內容。</p></div><div className="showcase-header-actions"><label>場景<select value={scene} onChange={(e) => setScene(e.target.value)}>{scenes.map((item) => <option key={item}>{item}</option>)}</select></label><div className="showcase-toggle" role="group" aria-label="日夜模式"><button type="button" className={time === "day" ? "selected" : ""} onClick={() => setTime("day")}>日間</button><button type="button" className={time === "night" ? "selected" : ""} onClick={() => setTime("night")}>夜間</button></div></div></header>
    <section className="showcase-grid">
      <aside className="showcase-rail"><div className="showcase-logo">＋ <span>定位平台</span></div><p className="showcase-label">主題樣式</p>{(Object.keys(themes) as ThemeKey[]).map((key) => <button type="button" key={key} className={theme === key ? "active" : ""} onClick={() => setTheme(key)}><i style={{ background: themes[key].colors[1] }} /> <span><strong>{themes[key].name}</strong><small>{themes[key].subtitle}</small></span></button>)}<p className="showcase-label">共用功能</p>{["首頁總覽", "人員與住民", "設備資產", "事件與 SOS", "交班清點", "報表中心"].map((item, index) => <div className="showcase-rail-item" key={item}><span>{["⌂", "♧", "◈", "!", "⇄", "▥"][index]}</span>{item}</div>)}<div className="showcase-rail-foot">目前預覽<br /><strong>{scene}</strong><br /><small>{time === "day" ? "日間模式" : "夜間模式"}</small></div></aside>
      <section className="showcase-main"><div className="showcase-theme-title"><div><span className="showcase-chip">目前主題</span><h2>{selected.name} <small>{selected.subtitle}</small></h2><p>{selected.use}</p></div><div className="showcase-swatches">{selected.colors.map((color) => <span key={color} style={{ background: color }} title={color} />)}</div></div>
        <div className="showcase-kpi-row"><div><small>定位對象</small><strong>48</strong><em>目前在線</em></div><div><small>今日工作</small><strong>12</strong><em>4 件待處理</em></div><div className="urgent"><small>安全事件</small><strong>1</strong><em>SOS 需要查看</em></div><div><small>導航狀態</small><strong>98%</strong><em>資料正常</em></div></div>
        <section className="showcase-map-card"><div className="showcase-map-head"><div><h3>{scene} · {navMode}地圖</h3><p>主題：{selected.name}　模式：{time === "day" ? "日間" : "夜間"}</p></div><div className="showcase-nav-modes">{navModes.map((mode) => <button type="button" className={navMode === mode ? "selected" : ""} key={mode} onClick={() => setNavMode(mode)}>{mode}</button>)}</div></div><div className="showcase-map"><div className="showcase-map-building building-a">台北101<br /><small>主場景</small></div><div className="showcase-map-building building-b">醫療中心<br /><small>12 個區域</small></div><div className="showcase-map-building building-c">廣場／避難點<br /><small>安全容量 320</small></div><div className="showcase-route route-one" /><div className="showcase-route route-two" /><span className="showcase-marker marker-blue">●</span><span className="showcase-marker marker-green">●</span><span className="showcase-marker marker-red">!</span><span className="showcase-marker marker-gold">◆</span><div className="showcase-map-caption">示範資料 · 不代表真實現場位置</div></div></section>
        <div className="showcase-panels"><section><h3>主題應用</h3><div className="showcase-list"><p><b>長照模式</b><span>住民、照護、交班、家屬聯絡</span></p><p><b>園區模式</b><span>樓層、設備、事件、路線回放</span></p><p><b>VR 模式</b><span>第一人稱、導覽、視點切換</span></p></div></section><section><h3>轉場規則</h3><div className="showcase-flow"><span>場景選擇</span><b>→</b><span>地圖載入</span><b>→</b><span>路線預覽</span><b>→</b><span>開始導航</span></div><small>動畫可跳過；減少動態時直接切換；SOS 永遠不會被轉場遮住。</small></section></div>
      </section>
    </section>
    <footer className="showcase-footer">展示板版本 0.1 · 三主題 × 多場景 × 日夜模式 × 2D／3D／VR · 合成資料預覽</footer>
  </main>;
}

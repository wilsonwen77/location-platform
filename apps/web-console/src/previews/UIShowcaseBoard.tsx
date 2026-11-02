import { useMemo, useState } from "react";

type ThemeKey = "care" | "command" | "immersive";
type TimeKey = "day" | "night";
type SurfaceKey = "light" | "black" | "google" | "care";
type GovernanceKey = "operations" | "government" | "land";

const themes: Record<ThemeKey, { name: string; subtitle: string; use: string; colors: string[] }> = {
  care: { name: "Calm Care", subtitle: "溫暖照護", use: "長照、醫院、家屬、遠距醫療", colors: ["#1769AA", "#159A9C", "#EAF4FB", "#D94B50"] },
  command: { name: "Ocean Command", subtitle: "空間指揮", use: "園區、工廠、民防、設備管理", colors: ["#071D33", "#1689D8", "#22C7D6", "#F0A52B"] },
  immersive: { name: "Spatial Night", subtitle: "沉浸探索", use: "3D、VR、導覽、空中與海下導航", colors: ["#08152B", "#39A9FF", "#7669F2", "#F4BC51"] },
};

const scenes = ["長照中心", "醫院", "工廠", "高科技園區", "社區住宅", "民防地圖", "台北101示範"];
const navModes = ["室內", "路上", "海上", "空中", "海下", "VR"];
const governanceModes: Record<GovernanceKey, { label: string; note: string }> = {
  operations: { label: "一般營運", note: "看人員、資產、事件與路線" },
  government: { label: "政府治理", note: "看跨單位事件、公共安全與資源" },
  land: { label: "國土規劃", note: "看土地、建物、交通與避難容量" },
};

export function UIShowcaseBoard() {
  const [theme, setTheme] = useState<ThemeKey>("care");
  const [time, setTime] = useState<TimeKey>("day");
  const [surface, setSurface] = useState<SurfaceKey>("light");
  const [scene, setScene] = useState("長照中心");
  const [navMode, setNavMode] = useState("室內");
  const [governance, setGovernance] = useState<GovernanceKey>("operations");
  const [gameMode, setGameMode] = useState("探索");
  const selected = themes[theme];
  const style = useMemo(() => ({ "--showcase-accent": selected.colors[1], "--showcase-deep": selected.colors[0], "--showcase-warm": selected.colors[3] } as React.CSSProperties), [selected]);

  return <main className={`showcase-board theme-${theme} time-${time} surface-${surface}`} style={style}>
    <header className="showcase-header"><div><p className="showcase-kicker">LOCATION PLATFORM · UI SHOWCASE</p><h1>多主題定位平台展示板</h1><p>先看方向，再決定正式施工；目前資料全部是示範內容。</p></div><div className="showcase-header-actions"><label>場景<select value={scene} onChange={(e) => setScene(e.target.value)}>{scenes.map((item) => <option key={item}>{item}</option>)}</select></label><div className="showcase-toggle" role="group" aria-label="日夜模式"><button type="button" className={time === "day" ? "selected" : ""} onClick={() => setTime("day")}>日間</button><button type="button" className={time === "night" ? "selected" : ""} onClick={() => setTime("night")}>夜間</button></div><div className="showcase-toggle" role="group" aria-label="底色模式"><button type="button" className={surface === "light" ? "selected" : ""} onClick={() => setSurface("light")}>淺色底</button><button type="button" className={surface === "care" ? "selected" : ""} onClick={() => setSurface("care")}>長照配色</button><button type="button" className={surface === "google" ? "selected" : ""} onClick={() => setSurface("google")}>Google白底</button><button type="button" className={surface === "black" ? "selected" : ""} onClick={() => setSurface("black")}>黑色底</button></div></div></header>
    <section className="showcase-grid">
      <aside className="showcase-rail"><div className="showcase-logo">＋ <span>定位平台</span></div><p className="showcase-label">主題樣式</p>{(Object.keys(themes) as ThemeKey[]).map((key) => <button type="button" key={key} className={theme === key ? "active" : ""} onClick={() => setTheme(key)}><i style={{ background: themes[key].colors[1] }} /> <span><strong>{themes[key].name}</strong><small>{themes[key].subtitle}</small></span></button>)}<p className="showcase-label">共用功能</p>{["首頁總覽", "人員與住民", "設備資產", "事件與 SOS", "交班清點", "報表中心"].map((item, index) => <div className="showcase-rail-item" key={item}><span>{["⌂", "♧", "◈", "!", "⇄", "▥"][index]}</span>{item}</div>)}<div className="showcase-rail-foot">目前預覽<br /><strong>{scene}</strong><br /><small>{time === "day" ? "日間模式" : "夜間模式"}</small></div></aside>
      <section className="showcase-main"><div className="showcase-theme-title"><div><span className="showcase-chip">目前主題</span><h2>{selected.name} <small>{selected.subtitle}</small></h2><p>{selected.use}</p></div><div className="showcase-swatches">{selected.colors.map((color) => <span key={color} style={{ background: color }} title={color} />)}</div></div>
        <div className="showcase-kpi-row"><div><small>定位對象</small><strong>48</strong><em>目前在線</em></div><div><small>今日工作</small><strong>12</strong><em>4 件待處理</em></div><div className="urgent"><small>安全事件</small><strong>1</strong><em>SOS 需要查看</em></div><div><small>導航狀態</small><strong>98%</strong><em>資料正常</em></div></div>
        <section className="showcase-map-card"><div className="showcase-map-head"><div><h3>{scene} · {navMode}地圖</h3><p>主題：{selected.name}　模式：{time === "day" ? "日間" : "夜間"}　視角：{governanceModes[governance].label}</p></div><div className="showcase-nav-modes">{navModes.map((mode) => <button type="button" className={navMode === mode ? "selected" : ""} key={mode} onClick={() => setNavMode(mode)}>{mode}</button>)}</div></div><div className="showcase-map"><div className="showcase-map-building building-a">台北101<br /><small>信義核心示範區</small></div><div className="showcase-map-building building-b">市政與醫療<br /><small>公共服務節點</small></div><div className="showcase-map-building building-c">廣場／避難點<br /><small>安全容量 320</small></div><div className="showcase-route route-one" /><div className="showcase-route route-two" /><span className="showcase-marker marker-blue">●</span><span className="showcase-marker marker-green">●</span><span className="showcase-marker marker-red">!</span><span className="showcase-marker marker-gold">◆</span><div className="showcase-map-caption">台北101周邊示範資料 · 不代表真實現場位置</div></div></section>
        <div className="showcase-panels"><section><h3>治理視角</h3><div className="showcase-mode-row">{(Object.keys(governanceModes) as GovernanceKey[]).map((key) => <button type="button" className={governance === key ? "selected" : ""} key={key} onClick={() => setGovernance(key)}>{governanceModes[key].label}</button>)}</div><p className="showcase-note">{governanceModes[governance].note}；同一張地圖依角色換一種看法。</p></section><section><h3>遊戲式操作</h3><div className="showcase-mode-row">{["探索", "任務", "演練"].map((mode) => <button type="button" className={gameMode === mode ? "selected" : ""} key={mode} onClick={() => setGameMode(mode)}>{mode}</button>)}</div><div className="showcase-flow"><span>選場景</span><b>→</b><span>點目標</span><b>→</b><span>看路線</span><b>→</b><span>完成任務</span></div><small>像網頁遊戲一樣點選即可操作；不要求消費者先學會複雜設定。</small></section></div>
        <section className="showcase-hardware"><div><h3>消費者硬體友善</h3><p>同一個展示板可依設備自動簡化，不會因手機、平板或低階電腦就不能使用。</p></div><div className="showcase-hardware-chips"><span>手機觸控</span><span>桌面滑鼠</span><span>鍵盤快捷鍵</span><span>低效能 2D</span><span>AR／VR 預留</span></div></section>
        <section className="showcase-data-sources"><div><h3>台北101資料來源狀態</h3><p>街道與建築先接政府公開圖資；室內模型保留授權入口，不把未取得的資料當成已完成。</p></div><div className="showcase-source-grid"><span><b>街道／建築外觀</b><em className="verified">已驗證可串接</em><small>臺北市 3D I3S 白模</small></span><span><b>國土規劃圖層</b><em className="verified">可作規劃底圖</em><small>國土測繪中心 3D 成果</small></span><span><b>台北101室內</b><em className="pending">需場館授權</em><small>樓層、商場、觀景台資料</small></span></div></section>
      </section>
    </section>
    <footer className="showcase-footer">展示板版本 0.2 · 三主題 × 多場景 × 台北101 × 治理視角 × 日夜／底色 · 合成資料預覽</footer>
  </main>;
}

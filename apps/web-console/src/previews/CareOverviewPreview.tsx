import { useState } from "react";

const navItems = ["首頁", "住民", "照護工作", "定位地圖", "交班", "遠距醫療", "報表"];
const customerMessages = [
  { customer: "王○○家屬", time: "10:16", text: "請問明天回診需要準備哪些資料？" },
  { customer: "陳○○家屬", time: "09:52", text: "下午探視時間可以幫忙安排嗎？" },
  { customer: "林○○家屬", time: "09:30", text: "謝謝護理師回報今天的活動狀況。" },
];

function CustomerMessageList({ onBack }: { onBack: () => void }) {
  return <section id="customer-message-list" className="care-card care-message-list" aria-label="顧客留言清單">
    <div className="care-card-head"><div><p className="care-eyebrow">顧客溝通</p><h2>顧客最新留言</h2></div><button type="button" className="care-link" onClick={onBack}>回到首頁</button></div>
    <p className="care-message-note">這裡集中顯示家屬與顧客留言，點選後可進入完整對話。</p>
    <div className="care-message-rows">{customerMessages.map((message) => <button type="button" className="care-message-row" key={`${message.customer}-${message.time}`}><span className="care-message-avatar">{message.customer.slice(0, 1)}</span><span><strong>{message.customer}</strong><small>{message.text}</small></span><time>{message.time}</time><b aria-hidden="true">›</b></button>)}</div>
  </section>;
}

export function CareOverviewPreview() {
  const [active, setActive] = useState("首頁");
  const [floor, setFloor] = useState("一樓");
  const [showMessages, setShowMessages] = useState(false);
  const openCustomerMessages = () => {
    setShowMessages(true);
    setActive("顧客留言");
    window.setTimeout(() => document.getElementById("customer-message-list")?.scrollIntoView({ behavior: "smooth", block: "start" }), 0);
  };
  const handleNav = (item: string) => {
    setActive(item);
    if (item === "顧客留言") setShowMessages(true);
  };
  return <main className="care-preview" aria-label="長照照護首頁預覽">
    <header className="care-topbar">
      <div className="care-brand"><span className="care-brand-mark">＋</span><div><strong>照護定位平台</strong><small>Care together, safely.</small></div></div>
      <div className="care-context"><span>桃園長照中心</span><span>今天 11 月 2 日</span><button type="button">王護理師⌄</button></div>
    </header>
    <div className="care-layout">
      <aside className="care-sidebar" aria-label="主要功能">
        {navItems.map((item, index) => <button key={item} type="button" className={active === item ? "active" : ""} onClick={() => handleNav(item)}><span aria-hidden="true">{["⌂", "♧", "✓", "⌖", "⇄", "▣", "▥"][index]}</span>{item}{item === "交班" && <em>3</em>}</button>)}
        <button type="button" className={active === "顧客留言" ? "active" : ""} onClick={() => handleNav("顧客留言")}><span aria-hidden="true">✉</span>顧客留言<em>3</em></button>
        <div className="care-sidebar-foot"><span className="care-dot" />系統正常<br /><small>最後同步：剛剛</small></div>
      </aside>
      <section className="care-content">
        <div className="care-heading"><div><p className="care-eyebrow">今天的照護工作</p><h1>早安，王護理師</h1><p>先處理需要你注意的事情，其他資訊都在下面。</p></div><button className="care-primary" type="button">＋ 新增照護紀錄</button></div>
        <div className="care-stats" aria-label="今日摘要">
          <article><span className="care-stat-icon blue">♧</span><div><small>目前住民</small><strong>48</strong><em>全部已點名</em></div></article>
          <article><span className="care-stat-icon green">✓</span><div><small>照護工作</small><strong>12</strong><em>4 件即將到期</em></div></article>
          <article className="care-stat-alert"><span className="care-stat-icon coral">!</span><div><small>需要處理</small><strong>3</strong><em>1 件高優先</em></div></article>
          <article><span className="care-stat-icon mint">♧</span><div><small>目前值班</small><strong>14</strong><em>2 人正在交班</em></div></article>
        </div>
        <div className="care-main-grid">
          <section className="care-card care-map-card"><div className="care-card-head"><div><h2>室內定位地圖</h2><p>一樓 · 48 位住民 · 14 位工作人員</p></div><div className="care-map-actions"><select value={floor} onChange={(event) => setFloor(event.target.value)} aria-label="選擇樓層"><option>一樓</option><option>二樓</option><option>三樓</option></select><button type="button">2D</button><button type="button" className="outline">3D</button></div></div><div className="care-map"><div className="care-room room-a">101<br /><small>王○○</small><i className="safe" /></div><div className="care-room room-b">102<br /><small>陳○○</small><i className="safe" /></div><div className="care-room room-c">103<br /><small>林○○</small><i className="warn" /></div><div className="care-room room-d">活動室<br /><small>12 人</small></div><div className="care-room room-e">護理站<br /><small>目前 3 人</small></div><div className="care-room room-f">遠距醫療室<br /><small>下一場 10:30</small></div><div className="care-room room-g">休息區<br /><small>6 人</small></div><span className="care-position" title="目前位置">●</span><div className="care-map-legend"><span><i className="safe" />正常</span><span><i className="warn" />需要注意</span><span><i className="person" />人員</span></div></div></section>
          <aside className="care-side-stack"><section className="care-card care-sos"><div className="care-card-head"><h2>SOS 需要立即處理</h2><span>1</span></div><p>房間 104 · 王○○</p><small>疑似跌倒 · 2 分鐘前</small><button type="button" className="care-danger">查看事件</button></section><section className="care-card"><div className="care-card-head"><h2>今日交班</h2><button type="button" className="care-link">查看全部</button></div><p className="care-handover-title">早班 → 午班</p><small>14:00–14:30 · 3 件重點更新</small><div className="care-avatars"><span>王</span><span>林</span><span>陳</span><span>＋1</span></div></section><section className="care-card"><div className="care-card-head"><h2>遠距醫療</h2><button type="button" className="care-link">進入候診</button></div><div className="care-tele-row"><span className="care-video">▣</span><div><strong>2 位等待中</strong><small>下一場 10:30</small></div><button type="button" className="care-primary small">加入</button></div></section></aside>
        </div>
        <section className="care-card care-activity"><div className="care-card-head"><h2>最近活動</h2><button type="button" className="care-link">查看時間線</button></div><div className="care-activity-grid"><div><span className="timeline-dot green" />10:20 <strong>陳○○移動到活動室</strong><small>定位來源：BLE + 手機 GPS</small></div><div><span className="timeline-dot blue" />10:14 <strong>照護工作已完成</strong><small>房間 214 · 林護理師</small></div><button type="button" className="care-activity-message" onClick={openCustomerMessages}><span className="timeline-dot coral" />10:08 <strong>顧客最新留言快覽</strong><small>{Array.from(customerMessages[0]?.text ?? "").slice(0, 15).join("")}</small><b>查看留言清單 ›</b></button></div></section>
        {showMessages && <CustomerMessageList onBack={() => { setShowMessages(false); setActive("首頁"); }} />}
        <p className="care-preview-note">預覽模式：這是新的 Calm Care UI 方向，資料目前使用示範內容，不代表真實住民資料。</p>
      </section>
    </div>
  </main>;
}

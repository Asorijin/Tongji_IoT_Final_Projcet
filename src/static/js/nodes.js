// Web consoles are local by default. MQTT clients can use a different Broker IP.
const links = [...document.querySelectorAll("nav a[data-port]")];
function updateLinks() {
  for (const link of links) {
    if (link.classList.contains("active")) continue;
    const host = localStorage.getItem("console-" + link.dataset.port) || location.hostname;
    link.href = location.protocol + "//" + host + ":" + link.dataset.port;
    link.title = link.href;
  }
}
updateLinks();
const editHosts = document.createElement("button");
editHosts.className = "btn btn-ghost btn-sm";
editHosts.textContent = "配置导航";
editHosts.onclick = () => {
  const remoteLinks = links.filter(link => !link.classList.contains("active"));
  const names = remoteLinks.map(link => link.dataset.port).join("、");
  const entry = prompt("按 " + names + " 顺序填三台控制台的 IPv4 或主机名，逗号分隔。留空恢复默认。跨机访问需在目标端显式开放 Web 监听。", remoteLinks.map(link => new URL(link.href).hostname).join(","));
  if (entry === null) return;
  const hosts = entry.trim() ? entry.split(/[,，]/).map(s => s.trim()) : ["","",""];
  if (hosts.length !== 3 || hosts.some(host => !/^[a-z0-9.-]*$/i.test(host))) {
    alert("请输入三项地址，不含协议和端口。");
    return;
  }
  remoteLinks.forEach((link, i) => localStorage.setItem("console-" + link.dataset.port, hosts[i]));
  updateLinks();
};
document.querySelector(".nav-links").append(editHosts);

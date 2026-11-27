import { bridgeConfigKey, loopbackOrigin, pairedIdentityKey, validIdentity } from "./local-app.mjs";

const target = document.querySelector("#target");
const status = document.querySelector("#status");
const allow = document.querySelector("#allow");
const allScope = document.querySelector("#all-scope");
const allowAll = document.querySelector("#allow-all");
const bridgeState = document.querySelector("#bridge-state");
const everySite = { origins: ["https://*/*"] };

async function showBridge() {
  if (!bridgeState) return;
  const saved = (await chrome.storage.local.get(bridgeConfigKey))[bridgeConfigKey];
  if (saved?.url) {
    bridgeState.textContent = `后台自动补全：已绑定拾穗 (${saved.url})，检测到缺原文时将自动复用当前浏览器下载。`;
    bridgeState.hidden = false;
  } else {
    bridgeState.textContent = "后台自动补全：等待连接拾穗（启动拾穗桌面应用或打开拾穗页面一次即可自动配对）。";
    bridgeState.hidden = false;
  }
}

async function offerAllSites() {
  if (await chrome.permissions.contains(everySite)) {
    allScope.textContent = "已授权全部 HTTPS 站点，可在扩展管理中撤销。";
    allScope.hidden = false;
    allowAll.hidden = true;
    return;
  }
  allScope.textContent = "授权全部 HTTPS 站点后，跨站 PDF 与学校 WebVPN 均可自动补全。扩展仅在拾穗发起下载时读取论文页与 PDF，不读其他标签页、密码或 Cookie。";
  allScope.hidden = false;
  allowAll.hidden = false;
  allowAll.onclick = async () => {
    try {
      await chrome.permissions.request(everySite);
    } finally {
      await offerAllSites();
    }
  };
}

async function showLocal(tab, local) {
  target.textContent = local;
  const reply = await chrome.tabs.sendMessage(tab.id, { type: "identity" }).catch(() => null);
  const identity = reply?.origin === local && validIdentity(reply.identity) ? reply.identity : null;
  if (!identity) {
    status.textContent = "读取不到拾穗身份。请刷新拾穗页面后再打开扩展。";
    return;
  }
  const showPaired = () => {
    status.textContent = "已绑定此拾穗数据目录。浏览器重启或端口变化后会自动恢复，可以关闭扩展并在拾穗中下载。";
    allow.hidden = true;
  };
  const saved = await chrome.storage.local.get(pairedIdentityKey);
  if (saved[pairedIdentityKey] === identity) {
    showPaired();
    return;
  }
  status.textContent = "仅在你亲自打开的拾穗页面上确认。绑定后，扩展可将已订阅的论文原文交给这个拾穗数据目录。";
  allow.textContent = "绑定当前拾穗";
  allow.hidden = false;
  allow.onclick = async () => {
    try {
      const active = await chrome.tabs.get(tab.id);
      if (loopbackOrigin(active.url) !== local) throw new Error();
      await chrome.storage.local.set({ [pairedIdentityKey]: identity });
      showPaired();
    } catch {
      status.textContent = "地址已变化，请回到拾穗重新打开扩展。";
    }
  };
}

async function showSite(url) {
  const site = { origins: [`${url.origin}/*`] };
  target.textContent = url.hostname;
  const showGranted = () => {
    status.textContent = "已授权。此后拾穗自动下载，不用再打开扩展。";
    allow.hidden = true;
  };
  if (await chrome.permissions.contains(site)) {
    showGranted();
    return;
  }
  status.textContent = "仅允许自动读取此站点的论文页。不读取学校密码或 Cookie。";
  allow.hidden = false;
  allow.onclick = async () => {
    try {
      if (await chrome.permissions.request(site)) showGranted();
    } catch {
      status.textContent = "该站点未获授权。";
    }
  };
}

try {
  const [tab] = await chrome.tabs.query({ currentWindow: true, active: true });
  const local = loopbackOrigin(tab?.url);
  const url = tab?.url?.startsWith("https://") ? new URL(tab.url) : null;
  if (local) await showLocal(tab, local);
  else if (url) await showSite(url);
  else status.textContent = "在论文原文页或拾穗页打开此扩展，即可查看连接状态与授权。";
  await showBridge();
  await offerAllSites();
} catch {
  status.textContent = "请在论文原文页重试。";
}

import { loopbackOrigin, pairedOriginKey } from "./local-app.mjs";

const target = document.querySelector("#target");
const status = document.querySelector("#status");
const allow = document.querySelector("#allow");

try {
  const [tab] = await chrome.tabs.query({ currentWindow: true, active: true });
  const local = loopbackOrigin(tab?.url);
  const url = tab?.url?.startsWith("https://") ? new URL(tab.url) : null;
  if (local) {
    target.textContent = local;
    const showPaired = () => {
      status.textContent = "已绑定此拾穗地址，可以关闭扩展并在拾穗中下载。";
      allow.hidden = true;
    };
    const saved = await chrome.storage.session.get(pairedOriginKey);
    if (saved[pairedOriginKey] === local) showPaired();
    else {
      status.textContent = "仅在你亲自打开的拾穗页面上确认。绑定后，扩展可将已订阅的论文原文交给此地址。";
      allow.textContent = "绑定当前拾穗地址";
      allow.hidden = false;
      allow.onclick = async () => {
        try {
          const active = await chrome.tabs.get(tab.id);
          if (loopbackOrigin(active.url) !== local) throw new Error();
          await chrome.storage.session.set({ [pairedOriginKey]: local });
          showPaired();
        } catch {
          status.textContent = "地址已变化，请回到拾穗重新打开扩展。";
        }
      };
    }
  } else if (!url) {
    status.textContent = "在论文原文页打开此扩展，即可为该站点授权一次。";
  } else {
    const site = { origins: [`${url.origin}/*`] };
    target.textContent = url.hostname;
    const showGranted = () => {
      status.textContent = "已授权。此后拾穗自动下载，不用再打开扩展。";
      allow.hidden = true;
    };
    if (await chrome.permissions.contains(site)) showGranted();
    else {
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
  }
} catch {
  status.textContent = "请在论文原文页重试。";
}

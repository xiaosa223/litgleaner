import assert from "node:assert/strict";
import test from "node:test";

import { shouldReport } from "../browser-extension/attention.mjs";
import { capturePdf } from "../browser-extension/capture.mjs";
import { loopbackOrigin, pairedIdentityKey, pairedWith } from "../browser-extension/local-app.mjs";

const pdfResponse = (content = "%PDF-1.7\nfixture") => new Response(content, { headers: { "Content-Type": "application/pdf" } });

function publisher(t, { doi = "10.1000/target", link = "/pdf", response, url = "https://publisher.example/article", stamp, ieeeDoi, anchors = [], contentType = "text/html" }) {
  t.mock.method(globalThis, "fetch", async () => {
    if (response instanceof Error) throw response;
    return response;
  });
  globalThis.location = new URL(url);
  globalThis.document = {
    contentType,
    querySelectorAll(selector) {
      if (selector.includes('"citation_doi"')) return [{ content: doi }];
      if (selector.includes('"citation_pdf_url"')) return [{ content: link }];
      if (selector.startsWith(".stats-document-abstract-doi") && ieeeDoi) return [{ href: ieeeDoi }];
      if (selector.includes('/stamp/') && stamp) return [{ href: stamp }];
      if (selector === "a[href]") return anchors.map((href) => ({ href: new URL(href, url).href }));
      return [];
    },
  };
  t.after(() => {
    delete globalThis.location;
    delete globalThis.document;
  });
}

test("只请求匹配当前论文的同站 PDF，使用浏览器已有登录态", async (t) => {
  const content = "%PDF-1.7\nfixture";
  publisher(t, { response: pdfResponse(content) });
  const result = await capturePdf("10.1000/target");
  assert.equal(atob(result.encoded), content);
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, "https://publisher.example/pdf");
  assert.equal(options.credentials, "same-origin");
  assert.equal(options.redirect, "error");
});

test("DOI 不符时不下载，也不导航", async (t) => {
  publisher(t, { link: "https://other.example/pdf" });
  assert.match((await capturePdf("10.1000/different")).error, /不是所选论文/);
  assert.equal(fetch.mock.callCount(), 0);
});

test("跨站 PDF 交给后台标签页导航，不在论文页跨站请求", async (t) => {
  publisher(t, { link: "https://pdf.cdn.example/target.pdf?token=1" });
  assert.deepEqual(await capturePdf("10.1000/target"), { navigate: "https://pdf.cdn.example/target.pdf?token=1" });
  assert.equal(fetch.mock.callCount(), 0);
});

test("同站 PDF 地址重定向时改为导航到该地址", async (t) => {
  publisher(t, { link: "/science/article/pii/S1/pdfft?md5=a", response: new TypeError("redirect") });
  assert.deepEqual(await capturePdf("10.1000/target"), { navigate: "https://publisher.example/science/article/pii/S1/pdfft?md5=a" });
});

test("站点登录页即使标为 PDF 也不回传", async (t) => {
  publisher(t, { response: new Response("<html>Sign in</html>", { headers: { "Content-Type": "application/pdf" } }) });
  assert.match((await capturePdf("10.1000/target")).error, /不是 PDF/);
});

test("WebVPN 页面从已改写的同站链接中找与 citation_pdf_url 路径一致的那一个", async (t) => {
  const vpn = "https://webvpn.uni.example/https/77726476706e";
  publisher(t, {
    url: `${vpn}/science/article/pii/S1`,
    link: "https://www.sciencedirect.com/science/article/pii/S1/pdfft?md5=a&pid=1",
    anchors: [`${vpn}/science/article/pii/S2/pdfft?md5=a&pid=1`, `${vpn}/science/article/pii/S1/pdfft?md5=a&pid=1&vpn-1`, "https://elsewhere.example/science/article/pii/S1/pdfft?md5=a&pid=1"],
    response: pdfResponse(),
  });
  assert.ok((await capturePdf("10.1000/target")).encoded);
  assert.equal(fetch.mock.calls[0].arguments[0], `${vpn}/science/article/pii/S1/pdfft?md5=a&pid=1&vpn-1`);
});

test("WebVPN 页面有多个同路径链接时不猜", async (t) => {
  const vpn = "https://webvpn.uni.example/https/77726476706e";
  publisher(t, {
    url: `${vpn}/doi/10.1000/target`, link: "https://www.wiley.example/doi/pdf/10.1000/target",
    anchors: [`${vpn}/doi/pdf/10.1000/target`, `${vpn}/a/doi/pdf/10.1000/target`],
  });
  assert.equal((await capturePdf("10.1000/target")).reason, "no-pdf");
  assert.equal(fetch.mock.callCount(), 0);
});

test("PDF 落地页在同站内读取文件", async (t) => {
  publisher(t, { url: "https://pdf.cdn.example/target.pdf?token=1", doi: "", link: "", contentType: "application/pdf", response: pdfResponse() });
  assert.ok((await capturePdf("10.1000/target", true, 0)).encoded);
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, "https://pdf.cdn.example/target.pdf?token=1");
  assert.equal(options.mode, "same-origin");
});

test("落地页不是 PDF 时提示登录，不下载", async (t) => {
  publisher(t, { url: "https://idp.uni.example/login", doi: "", link: "" });
  assert.equal((await capturePdf("10.1000/target", true, 0)).reason, "sign-in");
  assert.equal(fetch.mock.callCount(), 0);
});

test("IEEE 只跟随当前文章的官方 PDF 入口", async (t) => {
  const content = "%PDF-1.7\nfixture";
  publisher(t, { url: "https://ieeexplore.ieee.org/document/11689695", doi: "", ieeeDoi: "https://doi.org/10.1000/TARGET", link: "", stamp: "/stamp/stamp.jsp?arnumber=11689695",
    response: pdfResponse(content) });
  const result = await capturePdf("10.1000/target");
  assert.equal(atob(result.encoded), content);
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, "https://ieeexplore.ieee.org/stampPDF/getPDF.jsp?tp=&isnumber=&arnumber=11689695");
  assert.equal(options.mode, "same-origin");
});

test("IEEE 不跟随其他文章的 PDF 链接", async (t) => {
  publisher(t, { url: "https://ieeexplore.ieee.org/document/11689695", link: "", stamp: "/stamp/stamp.jsp?arnumber=11689696" });
  assert.equal((await capturePdf("10.1000/target")).reason, "no-pdf");
  assert.equal(fetch.mock.callCount(), 0);
});

function memoryStorage(initial = {}) {
  const data = { ...initial };
  return { async get(key) { return key in data ? { [key]: data[key] } : {}; } };
}

test("同一数据目录身份在端口变化后自动恢复绑定，身份不同仍需确认", async () => {
  const identity = "a".repeat(43);
  const storage = memoryStorage({ [pairedIdentityKey]: identity });
  assert.equal(loopbackOrigin("http://127.0.0.1:51234/topics"), "http://127.0.0.1:51234");
  assert.equal(loopbackOrigin("https://127.0.0.1:51234/"), null);
  assert.equal(await pairedWith(storage, identity), true);
  assert.equal(await pairedWith(storage, "b".repeat(43)), false);
  assert.equal(await pairedWith(storage, ""), false);
  assert.equal(await pairedWith(memoryStorage(), identity), false);
});

test("页面已加载完仍停在注入时的地址才提示用户，加载途中和已跳走时等下一次检查", () => {
  const url = "https://publisher.example/article";
  assert.equal(shouldReport(true, url, { url, status: "complete" }), true);
  assert.equal(shouldReport(true, url, { url, status: "loading" }), false);
  assert.equal(shouldReport(false, url, { url, status: "loading" }), true);
  assert.equal(shouldReport(false, url, { url: "https://publisher.example/next", status: "complete" }), false);
  assert.equal(shouldReport(false, url, null), false);
});

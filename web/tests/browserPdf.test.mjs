import assert from "node:assert/strict";
import test from "node:test";

import { capturePdf } from "../browser-extension/capture.mjs";

function publisher(t, { doi = "10.1000/target", link = "/pdf", response, url = "https://publisher.example/article", stamp, ieeeDoi }) {
  t.mock.method(globalThis, "fetch", async () => response);
  globalThis.location = new URL(url);
  globalThis.document = {
    querySelectorAll(selector) {
      if (selector.includes('"citation_doi"')) return [{ content: doi }];
      if (selector.includes('"citation_pdf_url"')) return [{ content: link }];
      if (selector.startsWith(".stats-document-abstract-doi") && ieeeDoi) return [{ href: ieeeDoi }];
      if (selector.includes('/stamp/') && stamp) return [{ href: stamp }];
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
  publisher(t, { response: new Response(content, { headers: { "Content-Type": "application/pdf" } }) });
  const result = await capturePdf("10.1000/target");
  assert.equal(atob(result.encoded), content);
  const [url, options] = fetch.mock.calls[0].arguments;
  assert.equal(url, "https://publisher.example/pdf");
  assert.equal(options.credentials, "same-origin");
  assert.equal(options.redirect, "error");
});

test("不请求跨站 PDF，也不会针对错误 DOI 发起下载", async (t) => {
  publisher(t, { link: "https://other.example/pdf" });
  assert.match((await capturePdf("10.1000/different")).error, /不是所选论文/);
  assert.match((await capturePdf("10.1000/target")).error, /找不到唯一/);
  assert.equal(fetch.mock.callCount(), 0);
});

test("站点登录页即使标为 PDF 也不回传", async (t) => {
  publisher(t, { response: new Response("<html>Sign in</html>", { headers: { "Content-Type": "application/pdf" } }) });
  assert.match((await capturePdf("10.1000/target")).error, /不是 PDF/);
});

test("IEEE 只跟随当前文章的官方 PDF 入口", async (t) => {
  const content = "%PDF-1.7\nfixture";
  publisher(t, { url: "https://ieeexplore.ieee.org/document/11689695", doi: "", ieeeDoi: "https://doi.org/10.1000/TARGET", link: "", stamp: "/stamp/stamp.jsp?arnumber=11689695",
    response: new Response(content, { headers: { "Content-Type": "application/pdf" } }) });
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

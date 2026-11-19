export async function capturePdf(expectedDoi) {
  if (location.protocol !== "https:") return { error: "请在 HTTPS 论文原文页使用扩展。" };
  const normal = (value) => value.trim().replace(/^(?:https?:\/\/(?:dx\.)?doi\.org\/|doi:\s*)/i, "").toLowerCase();
  const meta = (name) => [...document.querySelectorAll(`meta[name="${name}" i]`)].map((node) => node.content);
  const ieeeArticle = location.hostname === "ieeexplore.ieee.org" && /^\/document\/(\d+)\/?$/.exec(location.pathname)?.[1];
  const wanted = normal(expectedDoi);
  const inspect = () => {
    const ieeeDois = ieeeArticle ? [...document.querySelectorAll(".stats-document-abstract-doi a[href]")]
      .map(({ href }) => URL.parse(href, location.href))
      .filter((url) => url?.origin === "https://doi.org")
      .flatMap((url) => {
        try { return [decodeURIComponent(url.pathname.slice(1))]; }
        catch { return []; }
      }) : [];
    const identifiers = new Set([...meta("citation_doi"), ...ieeeDois].map(normal).filter(Boolean));
    const matches = identifiers.size === 1 && identifiers.has(wanted);
    const urls = new Set();
    if (!matches) return { matches, urls };

    const candidates = [...meta("citation_pdf_url"), ...[...document.querySelectorAll('link[type="application/pdf" i][rel="alternate"]')].map((node) => node.href)];
    for (const value of candidates.filter(Boolean)) {
      const url = URL.parse(value, location.href);
      if (url?.origin === location.origin && !url.username && !url.password) {
        url.hash = "";
        urls.add(url.href);
      }
    }
    if (!urls.size && ieeeArticle) {
      const hasPdfLink = [...document.querySelectorAll('a[href*="/stamp/"]')].some(({ href }) => {
        const url = URL.parse(href, location.href);
        return url?.origin === location.origin && url.pathname === "/stamp/stamp.jsp"
          && url.searchParams.get("arnumber") === ieeeArticle;
      });
      if (hasPdfLink) urls.add(new URL(`/stampPDF/getPDF.jsp?tp=&isnumber=&arnumber=${ieeeArticle}`, location.origin).href);
    }
    return { matches, urls };
  };

  let { matches, urls } = inspect();
  if ((!matches || !urls.size) && typeof MutationObserver === "function") {
    ({ matches, urls } = await new Promise((resolve) => {
      const observer = new MutationObserver(() => {
        const article = inspect();
        if (article.matches && article.urls.size) finish(article);
      });
      const finish = (article) => {
        observer.disconnect();
        clearTimeout(timeout);
        resolve(article);
      };
      const timeout = setTimeout(() => finish(inspect()), 3000);
      observer.observe(document, { subtree: true, childList: true, attributes: true });
    }));
  }
  if (!matches) {
    return { reason: "sign-in", error: "当前页面不是所选论文。请先完成学校登录，并打开显示所选 DOI 的论文页。" };
  }
  if (urls.size !== 1) return { reason: "no-pdf", error: "找不到唯一的同站原文 PDF。请下载后拖入拾穗。" };

  const max = 20 * 1024 * 1024;
  try {
    const response = await fetch([...urls][0], {
      mode: "same-origin", credentials: "same-origin", redirect: ieeeArticle ? "follow" : "error", signal: AbortSignal.timeout(20_000),
    });
    const type = response.headers.get("content-type")?.split(";")[0].trim();
    if (!response.ok || !response.body || !["application/pdf", "application/octet-stream"].includes(type)) {
      await response.body?.cancel();
      return { reason: "sign-in", error: "站点没有返回 PDF。请检查学校登录、订阅权限，或下载后手动添加。" };
    }
    const reader = response.body.getReader();
    const chunks = [];
    let length = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      length += value.length;
      if (length > max) {
        await reader.cancel();
        return { reason: "too-large", error: "PDF 超过 20 MB，请下载后手动添加。" };
      }
      chunks.push(value);
    }
    const bytes = new Uint8Array(length);
    let offset = 0;
    for (const chunk of chunks) {
      bytes.set(chunk, offset);
      offset += chunk.length;
    }
    if (new TextDecoder().decode(bytes.subarray(0, 5)) !== "%PDF-") return { error: "站点返回的不是 PDF。" };
    const binary = [];
    for (let start = 0; start < length; start += 0x8000) {
      binary.push(String.fromCharCode(...bytes.subarray(start, start + 0x8000)));
    }
    return { encoded: btoa(binary.join("")) };
  } catch {
    return { error: "无法从当前页面直接取得 PDF，请下载后手动添加。" };
  }
}

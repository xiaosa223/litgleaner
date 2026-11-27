export async function capturePdf(expectedDoi, landing = false, settleMs = 5000) {
  if (location.protocol !== "https:") return { error: "请在 HTTPS 论文原文页使用扩展。" };
  const max = 20 * 1024 * 1024;
  const plain = (value) => {
    const url = URL.parse(value ?? "", location.href);
    if (!url || url.protocol !== "https:" || url.username || url.password) return null;
    url.hash = "";
    return url;
  };
  const hasAny = (selector) => (document.querySelectorAll?.(selector)?.length ?? 0) > 0;
  const detectChallenge = () => {
    const title = String(document.title ?? "").trim().toLowerCase();
    const body = String(document.body?.innerText ?? "").slice(0, 4000).toLowerCase();
    if (
      hasAny('iframe[src*="challenges.cloudflare.com"], iframe[src*="recaptcha"], iframe[src*="hcaptcha.com"], .cf-turnstile, .g-recaptcha, .h-captcha, #challenge-running, #challenge-form, altcha-widget')
      || title === "just a moment..."
      || title.includes("client challenge")
      || title.includes("are you a robot")
      || title.includes("human verification")
      || body.includes("verify you are human")
      || body.includes("checking your browser before accessing")
      || body.includes("enable javascript and cookies to continue")
    ) {
      return { reason: "captcha", error: "站点要求人机验证，请在浏览器标签页完成后自动继续。" };
    }
    return null;
  };
  const isInterstitial = () => {
    const host = location.hostname.toLowerCase();
    const hasLoginInput = hasAny('input[type="password"]');
    if (hasLoginInput) return false;
    if (host === "doi.org" || host === "dx.doi.org" || host === "linkinghub.elsevier.com" || host === "id.elsevier.com") {
      return true;
    }
    if (hasAny('form input[name="SAMLResponse"], form input[name="RelayState"], form input[name="wresult"]')) {
      return true;
    }
    return false;
  };

  const challenge = detectChallenge();
  if (challenge) return challenge;

  const readPdf = async (href, redirect) => {
    let response;
    try {
      response = await fetch(href, { mode: "same-origin", credentials: "same-origin", redirect, signal: AbortSignal.timeout(20_000) });
    } catch {
      return { retry: true };
    }
    const type = response.headers.get("content-type")?.split(";")[0].trim();
    if (!response.ok || !response.body || !["application/pdf", "application/octet-stream"].includes(type)) {
      await response.body?.cancel();
      return { retry: true, reason: "sign-in", error: "站点没有返回 PDF。请检查学校登录、订阅权限，或下载后手动添加。" };
    }
    try {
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
      if (new TextDecoder().decode(bytes.subarray(0, 5)) !== "%PDF-") return { reason: "verify", error: "站点返回的不是 PDF。" };
      const binary = [];
      for (let start = 0; start < length; start += 0x8000) {
        binary.push(String.fromCharCode(...bytes.subarray(start, start + 0x8000)));
      }
      return { encoded: btoa(binary.join("")) };
    } catch {
      return { reason: "sign-in", error: "无法读取 PDF，请下载后手动添加。" };
    }
  };

  if (landing) {
    if (document.contentType !== "application/pdf" && settleMs > 0) await new Promise((resolve) => setTimeout(resolve, settleMs));
    const landedChallenge = detectChallenge();
    if (landedChallenge) return landedChallenge;
    if (document.contentType !== "application/pdf") {
      return { reason: "sign-in", error: "原文地址没有直接打开 PDF。需要学校登录时，完成登录后会自动继续。" };
    }
    const { retry, ...result } = await readPdf(plain(location.href)?.href ?? location.href, "error");
    return retry && !result.error ? { reason: "sign-in", error: "无法读取 PDF，请下载后手动添加。" } : result;
  }

  const normal = (value) => value.trim().replace(/^(?:https?:\/\/(?:dx\.)?doi\.org\/|doi:\s*)/i, "").toLowerCase();
  const isDoi = (value) => /^10\.\d{4,9}\/\S+$/.test(value);
  const meta = (name) => [...document.querySelectorAll(`meta[name="${name}" i]`)].map((node) => node.content);
  const ieeeArticle = location.hostname === "ieeexplore.ieee.org" && /^\/document\/(\d+)\/?$/.exec(location.pathname)?.[1];
  const piiMatch = /^\/science\/article\/(?:abs\/)?pii\/([A-Za-z0-9]+)\/?/i.exec(location.pathname);
  const wanted = normal(expectedDoi);
  const rewritten = (target) => {
    if (target.pathname.length < 2) return null;
    const found = new Set([...document.querySelectorAll("a[href]")]
      .map(({ href }) => plain(href))
      .filter((url) => url?.origin === location.origin && url.pathname.endsWith(target.pathname)
        && [...target.searchParams].every(([key, value]) => url.searchParams.get(key) === value))
      .map((url) => url.href));
    return found.size > 1 ? "ambiguous" : [...found][0] ?? null;
  };
  const publisherDois = () => {
    const out = [];
    for (const raw of [...meta("prism.doi"), ...meta("publication_doi"), ...meta("bepress_citation_doi"), ...meta("dc.identifier")]) {
      const cleaned = normal(String(raw ?? ""));
      if (isDoi(cleaned)) out.push(cleaned);
    }
    for (const node of document.querySelectorAll('a.doi[href*="doi.org/"], .doi a[href*="doi.org/"]')) {
      const url = URL.parse(node.href, location.href);
      if (url?.hostname?.endsWith("doi.org")) {
        try {
          const cleaned = normal(decodeURIComponent(url.pathname.slice(1)));
          if (isDoi(cleaned)) out.push(cleaned);
        } catch { /* ignore malformed encoding */ }
      }
    }
    const pathMatch = /\/(?:doi|article)\/(?:abs|full|epdf|pdfdirect|pdf)?\/?(10\.\d{4,9}\/[^?#]+)/i.exec(location.pathname);
    if (pathMatch) {
      try {
        const cleaned = normal(decodeURIComponent(pathMatch[1]).replace(/\/pdf$/i, ""));
        if (isDoi(cleaned)) out.push(cleaned);
      } catch { /* ignore malformed encoding */ }
    }
    return out;
  };
  const publisherLinks = () => {
    const urls = [];
    const anchors = [...document.querySelectorAll("a[href]")].map(({ href }) => plain(href)).filter(Boolean);
    for (const url of anchors) {
      const lowerPath = url.pathname.toLowerCase();
      if (piiMatch && lowerPath.includes(`/pii/${piiMatch[1].toLowerCase()}/pdfft`)) {
        urls.push(url.href);
      } else if (lowerPath.includes(`/doi/pdfdirect/${wanted}`) || lowerPath.includes(`/doi/pdf/${wanted}`)) {
        urls.push(url.href);
      } else if (lowerPath.includes(`/doi/epdf/${wanted}`)) {
        const direct = new URL(url.href);
        direct.pathname = direct.pathname.replace(/\/doi\/epdf\//i, "/doi/pdfdirect/");
        urls.push(direct.href);
      } else if (lowerPath.includes(`/content/pdf/${wanted}.pdf`)) {
        urls.push(url.href);
      } else if (lowerPath.endsWith(`/${wanted}/pdf`) && lowerPath.includes("/article/")) {
        urls.push(url.href);
      }
    }
    return [...new Set(urls)];
  };
  const inspect = () => {
    const ieeeDois = ieeeArticle ? [...document.querySelectorAll(".stats-document-abstract-doi a[href]")]
      .map(({ href }) => URL.parse(href, location.href))
      .filter((url) => url?.origin === "https://doi.org")
      .flatMap((url) => {
        try { return [decodeURIComponent(url.pathname.slice(1))]; }
        catch { return []; }
      }) : [];
    const primaryDois = [...meta("citation_doi"), ...ieeeDois].map(normal).filter(Boolean);
    const allDois = primaryDois.length ? primaryDois : publisherDois();
    const identifiers = new Set(allDois);
    const matches = identifiers.size === 1 && identifiers.has(wanted);
    const local = new Set();
    const remote = new Set();
    let ambiguous = false;
    if (!matches) return { matches, local, remote, ambiguous };

    const candidates = [...meta("citation_pdf_url"), ...[...document.querySelectorAll('link[type="application/pdf" i][rel="alternate"]')].map((node) => node.href)];
    for (const url of candidates.filter(Boolean).map(plain).filter(Boolean)) {
      const match = url.origin === location.origin ? url.href : rewritten(url);
      if (match === "ambiguous") ambiguous = true;
      else if (match) local.add(match);
      else remote.add(url.href);
    }
    if (!local.size && !remote.size && !ambiguous) {
      for (const href of publisherLinks()) {
        const url = plain(href);
        if (!url) continue;
        if (url.origin === location.origin) local.add(url.href);
        else remote.add(url.href);
      }
    }
    if (!local.size && ieeeArticle) {
      const hasPdfLink = [...document.querySelectorAll('a[href*="/stamp/"]')].some(({ href }) => {
        const url = URL.parse(href, location.href);
        return url?.origin === location.origin && url.pathname === "/stamp/stamp.jsp"
          && url.searchParams.get("arnumber") === ieeeArticle;
      });
      if (hasPdfLink) local.add(new URL(`/stampPDF/getPDF.jsp?tp=&isnumber=&arnumber=${ieeeArticle}`, location.origin).href);
    }
    return { matches, local, remote, ambiguous };
  };
  const ready = (article) => article.matches && (article.local.size > 0 || article.remote.size > 0);

  let article = inspect();
  if (!ready(article) && typeof MutationObserver === "function") {
    article = await new Promise((resolve) => {
      const observer = new MutationObserver(() => {
        const next = inspect();
        if (ready(next)) finish(next);
      });
      const finish = (next) => {
        observer.disconnect();
        clearTimeout(timeout);
        resolve(next);
      };
      const timeout = setTimeout(() => finish(inspect()), 3000);
      observer.observe(document, { subtree: true, childList: true, attributes: true });
    });
  }
  const postChallenge = detectChallenge();
  if (postChallenge) return postChallenge;
  if (!article.matches) {
    if (isInterstitial()) return { waiting: true };
    return { reason: "sign-in", error: "当前页面不是所选论文。请先完成学校登录，并打开显示所选 DOI 的论文页。" };
  }
  if (article.local.size === 1) {
    const [href] = article.local;
    const { retry, ...result } = await readPdf(href, ieeeArticle ? "follow" : "error");
    return retry ? { navigate: href } : result;
  }
  if (!article.ambiguous && !article.local.size && article.remote.size === 1) return { navigate: [...article.remote][0] };
  return { reason: "no-pdf", error: "找不到唯一的原文 PDF。请下载后拖入拾穗。" };
}

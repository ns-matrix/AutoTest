/**
 * PageInspectionEngine, SectionAnalyzer, MediaAssetAnalyzer & ElementDiscoveryEngine.
 */

async function analyzeSections(page) {
  return page.evaluate(() => {
    const clean = (v, n = 120) => String(v || '').replace(/\s+/g, ' ').trim().slice(0, n);
    const isVisible = el => {
      const st = window.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    };

    const specs = [
      { name: 'Header & Navigation', purpose: 'Top branding, navigation links, menus, and global search', query: 'header, [role="banner"], nav' },
      { name: 'Hero / Banner', purpose: 'Primary headline, hero media, and call-to-action', query: '.hero, [class*="hero"], main > section:first-of-type' },
      { name: 'Featured Cards / Listings', purpose: 'Product/item/content cards, prices, thumbnails, and actions', query: '[class*="card"], [class*="product"], [class*="grid"], [class*="list"]' },
      { name: 'Analytics & Charts', purpose: 'Data visualizations, metrics, and KPIs', query: 'canvas, [class*="chart"], [class*="analytics"], [class*="metric"]' },
      { name: 'Forms & User Inputs', purpose: 'Search boxes, filters, and data entry forms', query: 'form, [role="search"]' },
      { name: 'Tables & Data Grids', purpose: 'Structured tabular data, sorting, and pagination', query: 'table, [role="grid"], [class*="pagination"]' },
      { name: 'Footer', purpose: 'Secondary links, legal info, contact, and social links', query: 'footer, [role="contentinfo"]' }
    ];

    const sections = [];
    for (const s of specs) {
      const nodes = [...document.querySelectorAll(s.query)].filter(isVisible);
      if (!nodes.length) continue;
      const root = nodes[0];
      const interactiveCount = root.querySelectorAll('a,button,input,select,textarea,[role=button],[role=tab]').length;
      const mediaCount = root.querySelectorAll('img,video,audio,iframe,svg,canvas').length;
      const headings = [...root.querySelectorAll('h1,h2,h3')].slice(0, 4).map(h => clean(h.innerText, 70)).filter(Boolean);
      const scenarios = [];
      if (root.querySelector('input,select,textarea')) scenarios.push('Validate input handling and submission');
      if (root.querySelector('a,button,[role=tab]')) scenarios.push('Verify navigation and interactive controls');
      if (root.querySelector('img,video,canvas')) scenarios.push('Verify media loading and visual rendering');

      sections.push({
        name: s.name,
        purpose: s.purpose,
        matchedContainers: nodes.length,
        interactiveElements: interactiveCount,
        mediaElements: mediaCount,
        headings,
        textSample: clean(root.innerText, 240),
        potentialTestScenarios: scenarios
      });
    }
    return sections;
  });
}

async function discoverInteractiveElements(page) {
  return page.evaluate(() => {
    const clean = (v, n = 100) => String(v || '').replace(/\s+/g, ' ').trim().slice(0, n);
    const isVisible = el => {
      const st = window.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    };
    const buildSelector = el => {
      if (el.id) return `#${CSS.escape(el.id)}`;
      const testId = el.getAttribute('data-testid');
      if (testId) return `[data-testid="${testId.replace(/"/g, '\\"')}"]`;
      const name = el.getAttribute('name');
      const tag = el.tagName.toLowerCase();
      if (name) return `${tag}[name="${name.replace(/"/g, '\\"')}"]`;
      const aria = el.getAttribute('aria-label');
      if (aria) return `${tag}[aria-label="${aria.replace(/"/g, '\\"')}"]`;
      return '';
    };

    const counts = {
      buttons: document.querySelectorAll('button,[role=button],input[type=button],input[type=submit]').length,
      links: document.querySelectorAll('a').length,
      searchBoxes: document.querySelectorAll('input[type=search],[role=searchbox],input[placeholder*="search" i]').length,
      inputs: document.querySelectorAll('input:not([type=hidden]):not([type=button]):not([type=submit])').length,
      textareas: document.querySelectorAll('textarea').length,
      dropdowns: document.querySelectorAll('select,[role=combobox],[role=listbox]').length,
      checkboxes: document.querySelectorAll('input[type=checkbox],[role=checkbox]').length,
      radios: document.querySelectorAll('input[type=radio],[role=radio]').length,
      tabs: document.querySelectorAll('[role=tab]').length,
      modals: document.querySelectorAll('[role=dialog],dialog,.modal').length,
      tables: document.querySelectorAll('table,[role=grid]').length,
      pagination: document.querySelectorAll('[aria-label*="pagination" i],.pagination,[class*="pager"]').length,
      charts: document.querySelectorAll('canvas,[class*="chart"]').length,
      expandables: document.querySelectorAll('details,[aria-expanded]').length
    };

    const detailed = [...document.querySelectorAll('button,a,input,select,textarea,[role=tab],[role=button],[role=combobox],details,[aria-expanded]')]
      .filter(isVisible)
      .slice(0, 120)
      .map((el, i) => {
        const rect = el.getBoundingClientRect();
        return {
          id: `EL-${String(i + 1).padStart(3, '0')}`,
          type: el.getAttribute('role') || el.tagName.toLowerCase(),
          accessibleName: clean(el.getAttribute('aria-label') || el.innerText || el.getAttribute('placeholder') || el.title || el.value, 80),
          selector: buildSelector(el),
          href: el.getAttribute('href') || undefined,
          disabled: !!el.disabled,
          inViewport: rect.top >= 0 && rect.bottom <= window.innerHeight && rect.left >= 0 && rect.right <= window.innerWidth,
          position: { top: Math.round(rect.top), left: Math.round(rect.left), width: Math.round(rect.width), height: Math.round(rect.height) }
        };
      });

    return { counts, detailed };
  });
}

/**
 * Classifies rendered media assets into static-local, cdn, api-generated (only when
 * confirmed by network API JSON evidence), or inline.
 */
function analyzeMediaAssets(pageOrigin, inventoryImages = [], inventoryMedia = [], networkEvents = [], assetRequests = []) {
  const apiImageUrls = new Set();
  for (const ev of networkEvents) {
    if (ev.apiData?.items) {
      for (const it of ev.apiData.items) {
        for (const u of (it.imageUrls || [])) apiImageUrls.add(u);
      }
    }
  }

  const assetStatusMap = new Map(assetRequests.map(a => [a.url, a]));

  const classifyUrl = src => {
    if (!src || src.startsWith('data:') || src === '(inline)') return 'inline';
    if (apiImageUrls.has(src) || [...apiImageUrls].some(u => src.includes(u.split('?')[0].split('/').pop() || '___'))) {
      return 'api-generated';
    }
    try {
      const u = new URL(src, pageOrigin);
      if (u.origin === pageOrigin) return 'static-local';
      return 'cdn-or-remote';
    } catch {
      return 'static-local';
    }
  };

  const images = inventoryImages.map(img => {
    const originType = classifyUrl(img.src);
    const net = assetStatusMap.get(img.src);
    return {
      ...img,
      originType,
      httpStatus: net?.status ?? (img.broken ? 'failed-or-missing' : 'loaded')
    };
  });

  const media = inventoryMedia.map(m => ({
    ...m,
    originType: classifyUrl(m.src)
  }));

  return {
    summary: {
      totalImages: images.length,
      brokenImages: images.filter(i => i.broken).length,
      staticLocal: images.filter(i => i.originType === 'static-local').length,
      cdnOrRemote: images.filter(i => i.originType === 'cdn-or-remote').length,
      apiGenerated: images.filter(i => i.originType === 'api-generated').length,
      inline: images.filter(i => i.originType === 'inline').length,
      totalMedia: media.length,
      brokenMedia: media.filter(m => m.broken).length
    },
    images: images.slice(0, 60),
    media: media.slice(0, 40)
  };
}

module.exports = {
  analyzeSections,
  discoverInteractiveElements,
  analyzeMediaAssets
};

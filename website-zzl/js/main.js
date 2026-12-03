/* ZZL — Main JS */
(() => {
  'use strict';

  /* ── 인스타그램 피드 ── */
  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }
  // 이미지가 깨지면 깨진 칸을 숨기고, 전부 깨지면 섹션의 인스타그램 링크만 남긴다
  function bindIgErrors(grid) {
    grid.querySelectorAll('img').forEach(img => {
      img.addEventListener('error', () => {
        img.closest('.photo-cell')?.remove();
        if (!grid.querySelector('.photo-cell')) grid.closest('section')?.setAttribute('data-ig-empty', '');
      }, { once: true });
    });
  }
  // 대체 텍스트: 캡션이 있으면 캡션, 없으면 '쥬쥬랜드 인스타그램 릴스 · 2026년 10월 3일'처럼 게시물마다 다르게 (build.py 와 같은 규칙)
  function igAlt(p) {
    if (p.caption) return p.caption;
    const kind = /\/reel\//.test(p.permalink || '') ? '릴스' : '게시물';
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(p.timestamp || '');
    return `쥬쥬랜드 인스타그램 ${kind}` + (m ? ` · ${+m[1]}년 ${+m[2]}월 ${+m[3]}일` : '');
  }
  async function loadInstagramFeed() {
    const grid = document.getElementById('igFeed');
    if (!grid) return;
    if (grid.hasAttribute('data-ssg')) { bindIgErrors(grid); return; } // 빌드 시 렌더링됨
    try {
      const res = await fetch('data/instagram_feed.json', { cache: 'no-cache' });
      if (!res.ok) return;
      const { posts = [] } = await res.json();
      if (!posts.length) return;
      grid.innerHTML = posts.map(p => `
        <a href="${escapeHtml(p.permalink || '#')}" target="_blank" rel="noopener" class="photo-cell">
          <img src="${escapeHtml(p.image)}" alt="${escapeHtml(igAlt(p))}" loading="lazy">
          <span class="photo-log" aria-hidden="true">${escapeHtml((p.caption || '').slice(0, 24))}</span>
        </a>
      `).join('');
      bindIgErrors(grid);
    } catch {}
  }
  loadInstagramFeed();

  /* ── 스무스 스크롤 ── */
  document.querySelectorAll('a[href^="#"]').forEach(a => {
    a.addEventListener('click', e => {
      const target = document.querySelector(a.getAttribute('href'));
      if (!target) return;
      e.preventDefault();
      window.scrollTo({ top: target.offsetTop - 68, behavior: 'smooth' });
    });
  });

  /* ── 모바일 메뉴 ──
     버튼으로 열고 닫는다. 항목을 누르거나, 바깥을 누르거나(pointerdown), Esc, 포커스가 메뉴 밖으로 나가면 닫힌다.
     Esc로 닫으면 포커스를 메뉴 버튼으로 돌려준다. */
  const menuBtn = document.getElementById('navMenuBtn');
  const menu = document.getElementById('navMenu');
  if (menuBtn && menu) {
    const setMenu = (open, focusBtn = false) => {
      menu.hidden = !open;
      menuBtn.setAttribute('aria-expanded', String(open));
      menuBtn.setAttribute('aria-label', open ? '메뉴 닫기' : '메뉴 열기');
      menuBtn.classList.toggle('is-open', open);
      document.body.classList.toggle('menu-open', open); // 열려 있는 동안 떠 있는 작은 버튼(지도·시즌 효과)을 숨긴다
      if (open) menu.querySelector('a')?.focus({ preventScroll: true });
      else if (focusBtn) menuBtn.focus();
    };
    menuBtn.addEventListener('click', () => setMenu(menu.hidden));
    menu.addEventListener('click', e => { if (e.target.closest('a')) setMenu(false); });
    // 바깥 누르기: iOS Safari는 링크·버튼이 아닌 곳을 누르면 document 로 click 을 보내지 않으므로 pointerdown 으로 받는다
    document.addEventListener('pointerdown', e => {
      if (!menu.hidden && !menu.contains(e.target) && !menuBtn.contains(e.target)) setMenu(false);
    });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && !menu.hidden) setMenu(false, true); });
    menu.addEventListener('focusout', e => {
      const to = e.relatedTarget;
      if (!menu.hidden && to && !menu.contains(to) && to !== menuBtn) setMenu(false);
    });
    window.matchMedia('(min-width: 768px)').addEventListener('change', e => { if (e.matches) setMenu(false); });
  }

  /* ── 플로팅 버튼 ── */
  const floatBtn = document.getElementById('floatBtn');
  const guidemapSection = document.getElementById('guidemap');
  if (guidemapSection) {
    new IntersectionObserver(entries => {
      entries.forEach(e => floatBtn?.classList.toggle('show', !e.isIntersecting));
    }, { threshold: 0.1 }).observe(guidemapSection);
  }

  /* ── 클릭 추적 (GA4 + Clarity) ──
     data-track="이벤트명" data-cta="위치" 가 붙은 링크·버튼을 누르면 이벤트 전송.
     GA4 관리 > 이벤트에서 booking_click 을 '주요 이벤트'로 표시하면 전환으로 집계됩니다. */
  document.addEventListener('click', e => {
    const el = e.target.closest('[data-track]');
    if (!el) return;
    const name = el.dataset.track;
    const cta = el.dataset.cta || '';
    try { window.gtag?.('event', name, { cta_location: cta, link_url: el.href || '' }); } catch {}
    try { window.clarity?.('event', cta ? `${name}:${cta}` : name); } catch {}
  });

  /* ── 자주 묻는 질문: '질문 더 보기'로 나머지 펼치기 / 접기 ── */
  document.addEventListener('click', e => {
    const btn = e.target.closest('[data-faq-more]');
    if (!btn) return;
    const list = btn.closest('.faq-list');
    const extras = list.querySelectorAll('[data-faq-extra]');
    const open = btn.getAttribute('aria-expanded') !== 'true';
    extras.forEach(el => { el.hidden = !open; if (!open) el.open = false; });
    btn.setAttribute('aria-expanded', String(open));
    btn.firstChild.textContent = open ? '접기 ' : '질문 더 보기 ';
    btn.querySelector('.faq-more-count').textContent = open ? '' : `+${extras.length}`;
    if (open) extras[0]?.querySelector('summary')?.focus({ preventScroll: true });
    // 접은 뒤 버튼이 화면 위로 밀려났으면 질문 목록 처음으로 돌아간다
    else requestAnimationFrame(() => { if (btn.getBoundingClientRect().top < 80) list.scrollIntoView({ block: 'start' }); });
  });

  /* ── 모바일 하단 예약 바: 히어로 예약 버튼을 지나 스크롤하면 표시 ── */
  const bookingBar = document.getElementById('bookingBar');
  const heroBooking = document.getElementById('bookingBtnHero');
  if (bookingBar && heroBooking) {
    const barLinks = bookingBar.querySelectorAll('a');
    new IntersectionObserver(([entry]) => {
      const show = !entry.isIntersecting && entry.boundingClientRect.top < 0;
      bookingBar.classList.toggle('show', show);
      bookingBar.setAttribute('aria-hidden', String(!show));
      barLinks.forEach(a => a.setAttribute('tabindex', show ? '0' : '-1'));
      document.body.classList.toggle('has-booking-bar', show);
    }).observe(heroBooking);
  }

  /* ── 푸터 연도 ── */
  const fy = document.getElementById('footerYear');
  if (fy) fy.textContent = new Date().getFullYear();

  /* ── 가이드맵 이미지 에러 처리 ── */
  const gmapImg     = document.getElementById('gmapImg');
  const gmapMissing = document.getElementById('gmapMissing');
  const btnMapZoom  = document.getElementById('btnMapZoom');
  const gmapPreview = document.getElementById('gmapPreview');
  let guideMapLoaded = false;

  if (gmapImg) {
    gmapImg.addEventListener('load',  () => { guideMapLoaded = true; });
    gmapImg.addEventListener('error', () => {
      guideMapLoaded = false;
      gmapImg.style.display = 'none';
      if (gmapMissing) gmapMissing.style.display = 'flex';
      if (btnMapZoom)  btnMapZoom.style.display  = 'none';
      const dl = document.getElementById('dlGuideMap');
      if (dl) dl.style.display = 'none';
    });
    if (gmapImg.complete && gmapImg.naturalWidth > 0) guideMapLoaded = true;
  }

  /* ── 가이드맵 모달 ── */
  const mapModal      = document.getElementById('mapModal');
  const mapModalClose = document.getElementById('mapModalClose');
  const mapModalImg   = document.getElementById('mapModalImg');
  const mapModalArea  = document.getElementById('mapModalArea');
  let sc = 1, px = 0, py = 0;

  // 모달 이미지는 data-src → 열 때 처음 로드 (페이지 로딩 시 대용량 원본을 받지 않도록)
  function loadDeferredImg(img) { if (img && !img.src && img.dataset.src) img.src = img.dataset.src; }

  function openModal()  { if (!guideMapLoaded) return; loadDeferredImg(mapModalImg); mapModal.classList.add('open'); mapModal.setAttribute('aria-hidden','false'); document.body.style.overflow='hidden'; sc=1;px=0;py=0;applyT(); }
  function closeModal() { mapModal.classList.remove('open'); mapModal.setAttribute('aria-hidden','true'); document.body.style.overflow=''; }
  function applyT()     { mapModalImg.style.transform=`translate(${px}px,${py}px) scale(${sc})`; }

  btnMapZoom?.addEventListener('click', () => { location.href = '/dogam'; });
  gmapPreview?.addEventListener('click', () => { if (guideMapLoaded) location.href = '/dogam'; });
  mapModalClose?.addEventListener('click', closeModal);
  document.addEventListener('keydown', e => { if (e.key==='Escape' && mapModal?.classList.contains('open')) closeModal(); });

  // 모달 외부 클릭 닫기
  mapModal?.addEventListener('click', e => { if (e.target === mapModal) closeModal(); });

  // 터치 줌/팬
  let ld=0,lt=0,pan=false,psx=0,psy=0,ppx=0,ppy=0;
  mapModalArea?.addEventListener('touchstart', e => {
    if (e.touches.length===2) { ld=Math.hypot(e.touches[0].clientX-e.touches[1].clientX,e.touches[0].clientY-e.touches[1].clientY); }
    else if (e.touches.length===1) {
      const now=Date.now();
      if(now-lt<300){sc=sc>1.5?1:2.5;px=0;py=0;applyT();lt=0;return;}
      lt=now;pan=true;psx=e.touches[0].clientX;psy=e.touches[0].clientY;ppx=px;ppy=py;
    }
  },{passive:true});
  mapModalArea?.addEventListener('touchmove', e => {
    if(e.touches.length===2){const d=Math.hypot(e.touches[0].clientX-e.touches[1].clientX,e.touches[0].clientY-e.touches[1].clientY);sc=Math.min(Math.max(sc*(d/ld),1),5);ld=d;applyT();}
    else if(e.touches.length===1&&pan&&sc>1){px=ppx+(e.touches[0].clientX-psx);py=ppy+(e.touches[0].clientY-psy);applyT();}
  },{passive:true});
  mapModalArea?.addEventListener('touchend',()=>{pan=false;});
  mapModalArea?.addEventListener('wheel',e=>{e.preventDefault();sc=Math.min(Math.max(sc*(e.deltaY<0?1.12:0.89),1),5);if(sc===1){px=0;py=0;}applyT();},{passive:false});

  // 마우스 드래그
  let md=false,msx=0,msy=0,mpx=0,mpy=0;
  mapModalArea?.addEventListener('mousedown',e=>{if(sc<=1)return;md=true;msx=e.clientX;msy=e.clientY;mpx=px;mpy=py;mapModalArea.classList.add('dragging');});
  document.addEventListener('mousemove',e=>{if(!md)return;px=mpx+(e.clientX-msx);py=mpy+(e.clientY-msy);applyT();});
  document.addEventListener('mouseup',()=>{md=false;mapModalArea?.classList.remove('dragging');});

  // 화면 회전 시 줌/팬 리셋 (비율 깨짐 방지)
  window.addEventListener('orientationchange', () => setTimeout(() => {
    if (mapModal?.classList.contains('open')) { sc=1; px=0; py=0; applyT(); }
  }, 150));

  /* ── 프로그램 로딩 ── */
  async function loadPrograms() {
    const c = document.getElementById('programsList');
    if (!c || c.hasAttribute('data-ssg')) return; // 빌드 시 렌더링됨

    const dayLabel = (t, group) => `<div class="prog-day" data-group="${group}">${t}</div>`;
    const row = (name, time) => `
      <div class="prog-row">
        <span class="prog-name">${escapeHtml(name)}</span>
        <span class="prog-time">${escapeHtml(time)}</span>
      </div>`;

    try {
      const res = await fetch('data/programs.json', { cache: 'no-cache' });
      if (!res.ok) throw new Error();
      const { weekday=[], weekend=[] } = await res.json();
      let html = '';

      if (weekday.length) {
        html += dayLabel('WEEKDAY (TUE-FRI)', 'weekday');
        weekday.forEach(p => { html += row(p.name, p.time); });
      }
      if (weekend.length) {
        if (weekday.length) html += '<div class="prog-gap"></div>';
        html += dayLabel('WEEKEND &amp; HOLIDAY', 'weekend');
        weekend.forEach(p => { html += row(p.name, p.time); });
      }
      if (!html) html = '<div class="prog-empty">NO_PROGRAMS_REGISTERED</div>';
      c.innerHTML = html;
    } catch {
      c.innerHTML = '<div class="prog-empty">SCHEDULE_UNAVAILABLE</div>';
    }
  }
  loadPrograms();

  /* ── info.json (먹이체험 + 이용수칙) 로딩 ── */
  async function loadInfo() {
    const fl = document.getElementById('feedingList');
    const cl = document.getElementById('conductList');
    const flSsg = fl?.hasAttribute('data-ssg'), clSsg = cl?.hasAttribute('data-ssg');
    if (flSsg && clSsg) return; // 빌드 시 렌더링됨
    try {
      const res = await fetch('data/info.json', { cache: 'no-cache' });
      if (!res.ok) return;
      const { feeding=[], conduct=[] } = await res.json();

      // 먹이체험
      if (fl && !flSsg && feeding.length) {
        fl.innerHTML = feeding.map(f => `
          <li>
            <span class="font-ko text-white font-semibold">${escapeHtml(f.type)}:</span>
            <span class="font-ko">
              ${f.feed ? `${escapeHtml(f.feed)} / ` : ''}${escapeHtml(f.animals)}
            </span>
          </li>`).join('');
      }

      // 이용수칙 (한영 병기)
      if (cl && !clSsg && conduct.length) {
        // 3열 배치용 그룹핑
        const cols = [[], [], []];
        conduct.forEach((r, i) => cols[i % 3].push(r));
        cl.innerHTML = cols.map(col => `
          <div class="space-y-4">
            ${col.map(r => `
              <div>
                <div class="conduct-en">- ${escapeHtml(r.en)}</div>
                <div class="conduct-ko">　${escapeHtml(r.ko)}</div>
              </div>`).join('')}
          </div>`).join('');
      }
    } catch {}
  }
  loadInfo();

  /* ── 설정(이메일) ── */
  async function loadSettings() {
    try {
      const res = await fetch('data/settings.json', { cache: 'no-cache' });
      if (!res.ok) return;
      const { biz_email, group_booking_url } = await res.json();
      // 단체 예약: settings.json 의 기본 주소에 위치별 UTM(utm_campaign = data-cta)을 붙인다.
      // 예약 앱이 접수 때 UTM을 저장해 '홈페이지에서 온 예약'을 구분한다.
      const withUtm = (base, cta) => {
        const u = new URL(base);
        u.search = new URLSearchParams({ utm_source: 'homepage', utm_medium: 'cta', utm_campaign: cta || 'homepage' });
        return u.href;
      };
      if (group_booking_url) document.querySelectorAll('[data-group-booking]').forEach(a => { a.href = withUtm(group_booking_url, a.dataset.cta); });
      const bl = document.getElementById('bizEmailLink');
      if (biz_email && bl) bl.href = `mailto:${biz_email}?subject=%5BZZL%20PARTNERSHIP%5D%20%EC%A0%9C%ED%9C%B4%20%EB%AC%B8%EC%9D%98`;
    } catch {}
  }
  loadSettings();

  /* ── 예매 상품 로딩 ── */
  async function loadProducts() {
    try {
      const res = await fetch('data/products.json', { cache: 'no-cache' });
      if (!res.ok) return;
      const { products=[] } = await res.json();

      // 첫 번째 상품의 booking_url로 예약 버튼(data-booking) 전체 업데이트
      if (products.length && products[0].booking_url) {
        const url = products[0].booking_url;
        document.querySelectorAll('[data-booking]').forEach(el => { el.href = url; });
      }

      if (!products.length) return;

      const slot  = document.getElementById('productSlot');
      const empty = document.getElementById('productEmpty');
      if (!slot || slot.hasAttribute('data-ssg')) return; // 빌드 시 렌더링됨
      empty?.remove();

      // 첫 번째 상품만 슬롯에 표시 (나머지는 row로 추가 가능)
      const p = products[0];
      const rate = p.discount_rate ?? (p.original_price && p.sale_price && p.original_price > p.sale_price
        ? Math.round((1 - p.sale_price / p.original_price) * 100) : 0);
      const imgSrc = p.image || p.og_image || null;

      // slot 자체가 card-frame 이므로 안쪽 내용만 채운다
      slot.innerHTML = `
          <div class="aspect-[4/5] bg-[#111] mb-5 overflow-hidden relative">
            ${imgSrc
              ? `<img src="${escapeHtml(imgSrc)}" alt="쥬쥬랜드 1인 입장권" loading="lazy" class="w-full h-full object-cover mix-blend-luminosity hover:mix-blend-normal transition duration-500">`
              : `<div class="w-full h-full flex items-center justify-center"><span class="text-4xl">🎟</span></div>`}
          </div>
          <div class="mono text-[10px] text-gray-500 mb-1">TICKET PRICE · <span class="font-ko">입장 요금</span></div>
          <div class="text-sm font-bold text-white mb-3">1인 입장권</div>
          <div class="flex items-center gap-3 flex-wrap mb-5">
            <div class="mono text-3xl font-bold text-[#D4FF00]">₩ ${Number(p.sale_price).toLocaleString()}</div>
            ${p.original_price && p.original_price > p.sale_price ? `
              <div class="flex flex-col items-start gap-1">
                <span class="mono text-[11px] text-gray-500 line-through">${Number(p.original_price).toLocaleString()}원</span>
                ${rate ? `<span class="tag-badge text-[10px] px-2 py-0.5">SALE ${rate}%</span>` : ''}
              </div>` : ''}
          </div>
          <a href="${escapeHtml(p.booking_url)}" target="_blank" rel="noopener" id="bookingBtnEmpty"
             data-booking data-track="booking_click" data-cta="ticket_card"
             class="mt-auto block w-full py-4 border border-[#D4FF00]/40 text-sm font-bold text-[#D4FF00] text-center hover:bg-[#D4FF00] hover:text-black transition">
            네이버 예약하기 →
          </a>`;

      // 추가 상품이 있으면 아래에 작은 카드로 표시
      if (products.length > 1) {
        const extra = document.createElement('div');
        extra.className = 'mt-4 space-y-3';
        products.slice(1).forEach(p2 => {
          const r2 = p2.discount_rate ?? 0;
          extra.innerHTML += `
            <div class="card-frame p-4 flex justify-between items-center cursor-pointer"
                 onclick="window.open('${p2.booking_url}','_blank')">
              <div>
                <div class="text-sm font-bold">${p2.name}</div>
                ${p2.valid_until ? `<div class="mono text-[9px] text-gray-600">VALID: ${p2.valid_until}</div>` : ''}
              </div>
              <div class="text-right">
                ${r2 ? `<div class="tag-badge mb-1">-${r2}%</div>` : ''}
                <div class="mono text-[#D4FF00] font-bold">₩${Number(p2.sale_price).toLocaleString()}</div>
              </div>
            </div>`;
        });
        slot.appendChild(extra);
      }
    } catch {}
  }
  loadProducts();

  /* ── 공지 Swiper ── */
  async function loadNotices() {
    const wrapper = document.getElementById('noticesWrapper');
    if (wrapper?.hasAttribute('data-ssg')) { // 빌드 시 렌더링됨
      initSwiper(wrapper.querySelectorAll('.swiper-slide').length > 1);
      return;
    }
    try {
      const res = await fetch('data/notices.json', { cache: 'no-cache' });
      if (!res.ok) return;
      const { notices=[] } = await res.json();
      if (!notices.length) { initSwiper(false); return; }
      if (wrapper) wrapper.innerHTML = ''; // SSG 정적 콘텐츠 제거 후 최신 데이터로 교체
      notices.forEach(n => {
        const slide = document.createElement('div');
        slide.className = 'swiper-slide';
        const img = `<img src="${escapeHtml(n.image)}" alt="${escapeHtml(n.alt||'공지')}" class="notice-img" loading="lazy">`;
        const inner = n.link ? `<a href="${escapeHtml(n.link)}" target="_blank" rel="noopener">${img}</a>` : img;
        slide.innerHTML = inner;
        wrapper?.appendChild(slide);
      });
      initSwiper(notices.length > 1);
    } catch { initSwiper(false); }
  }
  // Swiper(JS·CSS)는 첫 화면에 필요 없으므로, 공지 섹션이 화면에 가까워질 때만 jsDelivr에서 불러온다.
  // 불러오기 전에도 첫 장만 같은 높이로 보이도록 기본 배치는 style.css 「Swiper 공지」에 있다.
  const SWIPER_URL = 'https://cdn.jsdelivr.net/npm/swiper@11.1.15/swiper-bundle.min';
  let swiperLib;
  function loadSwiperLib() {
    const load = (tag, attrs) => new Promise((resolve, reject) => {
      const el = Object.assign(document.createElement(tag), attrs, { onload: resolve, onerror: reject });
      document.head.appendChild(el);
    });
    if (!swiperLib) swiperLib = Promise.all([
      load('link', { rel: 'stylesheet', href: `${SWIPER_URL}.css` }),
      load('script', { src: `${SWIPER_URL}.js` }),
    ]);
    return swiperLib;
  }
  function initSwiper(loop) {
    const el = document.querySelector('.notices-swiper');
    if (!el || el.dataset.swiper) return;
    el.dataset.swiper = 'pending';
    // CSS·JS 중 하나라도 못 불러오거나 초기화가 실패하면 공지를 세로 목록으로 모두 보인다 (style.css 「fallback」).
    // 'ready'는 Swiper 초기화가 끝난 뒤에만 붙인다.
    const start = () => loadSwiperLib().then(() => {
      if (typeof Swiper !== 'function') throw new Error('Swiper not loaded');
      new Swiper(el, {
        loop, grabCursor: true, keyboard: { enabled: true },
        autoplay: loop ? { delay: 4500, disableOnInteraction: false, pauseOnMouseEnter: true } : false,
        pagination: { el: '.swiper-pagination', clickable: true },
        navigation: { nextEl: '.swiper-button-next', prevEl: '.swiper-button-prev' },
      });
      el.dataset.swiper = 'ready';
    }).catch(() => { el.dataset.swiper = 'fallback'; });
    if (!('IntersectionObserver' in window)) return start();
    const io = new IntersectionObserver(entries => {
      if (!entries.some(e => e.isIntersecting)) return;
      io.disconnect();
      start();
    }, { rootMargin: '800px 0px' });
    io.observe(el);
  }
  loadNotices().then(() => {
    if (document.getElementById('noticePlaceholder')) initSwiper(false);
  });

  /* ── 리뷰 무한 루프 슬라이더 ── */
  function initReviewSlider() {
    const outer    = document.getElementById('reviewsOuter');
    const track    = document.getElementById('reviewsTrack');
    const dotsWrap = document.getElementById('reviewDots');
    if (!outer || !track) return;

    const origCards = Array.from(track.querySelectorAll('.review-card'));
    const TOTAL = origCards.length;
    if (!TOTAL) return;

    // 원본 카드를 뒤에 복사 → [0..N-1 원본] [0..N-1 클론]
    origCards.forEach(c => {
      const clone = c.cloneNode(true);
      clone.setAttribute('aria-hidden', 'true');
      track.appendChild(clone);
    });

    const INTERVAL = 4500;
    const ANIM_MS  = 300;
    let idx = 0;
    let timer;
    let touchStartX = 0;

    function cardW() { return origCards[0].offsetWidth + 24; }

    function move(i, animated = true) {
      idx = i;
      track.style.transition = animated
        ? `transform ${ANIM_MS}ms cubic-bezier(0.25,0.46,0.45,0.94)`
        : 'none';
      // 첫 카드(0)는 폭을 잴 필요가 없다 — 페이지를 읽는 도중 offsetWidth 를 읽으면 화면 전체 배치를 강제로 다시 계산해 느려진다
      track.style.transform = idx ? `translateX(-${idx * cardW()}px)` : 'translateX(0px)';
      updateDots(((idx % TOTAL) + TOTAL) % TOTAL);
    }

    // 클론 구간에 진입했으면 애니메이션 끝난 뒤 원본으로 순간 이동
    function wrapAfter() {
      if (idx >= TOTAL) {
        setTimeout(() => move(idx - TOTAL, false), ANIM_MS + 20);
      }
    }

    function buildDots() {
      if (!dotsWrap) return;
      dotsWrap.innerHTML = '';
      for (let i = 0; i < TOTAL; i++) {
        const dot = document.createElement('div');
        dot.style.cssText = 'width:6px;height:6px;border:1px solid rgba(212,255,0,0.4);border-radius:0;transition:all 0.25s;cursor:pointer;flex-shrink:0;';
        dot.addEventListener('click', () => { move(i); resetTimer(); });
        dotsWrap.appendChild(dot);
      }
      updateDots(0);
    }

    function updateDots(active) {
      if (!dotsWrap) return;
      dotsWrap.querySelectorAll('div').forEach((d, i) => {
        d.style.background  = i === active ? '#D4FF00' : 'transparent';
        d.style.borderColor = i === active ? '#D4FF00' : 'rgba(212,255,0,0.3)';
        d.style.width       = i === active ? '20px'   : '6px';
      });
    }

    function advance()    { move(idx + 1); wrapAfter(); }
    function startTimer() { timer = setInterval(advance, INTERVAL); }
    function stopTimer()  { clearInterval(timer); }
    function resetTimer() { stopTimer(); startTimer(); }

    buildDots();
    move(0, false);
    startTimer();

    outer.addEventListener('mouseenter', stopTimer);
    outer.addEventListener('mouseleave', startTimer);

    outer.addEventListener('touchstart', e => {
      touchStartX = e.touches[0].clientX;
      stopTimer();
    }, { passive: true });

    outer.addEventListener('touchend', e => {
      const diff = touchStartX - e.changedTouches[0].clientX;
      if (Math.abs(diff) > 40) {
        if (diff > 0) {
          // 왼쪽 스와이프 → 다음
          move(idx + 1);
          wrapAfter();
        } else {
          // 오른쪽 스와이프 → 이전; idx=0이면 클론 끝에서 역방향으로 시작
          if (idx === 0) {
            move(TOTAL, false);
            requestAnimationFrame(() => requestAnimationFrame(() => move(TOTAL - 1)));
          } else {
            move(idx - 1);
          }
        }
      }
      setTimeout(startTimer, 2500);
    }, { passive: true });

    window.addEventListener('resize', () => move(idx % TOTAL, false));
  }
  initReviewSlider();


})();

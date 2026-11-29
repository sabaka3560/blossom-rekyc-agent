// Keep the synchronous HTML helper for the ops and merchant views.
(() => {
  const imageUrl = name => `/static/blossom/${name}.png?v=flower`;
  const states = new Set(['happy', 'listening', 'speaking']);
  const face = (size, { spin = false, orbit = false } = {}) => {
    const width = Math.max(1, Math.round(Number(size) || 40));
    const small = width <= 40;
    const live = !small && (spin || orbit);
    const label = orbit ? 'Blossom. Drag or use the arrow keys to turn. Press Home to face forward.' : 'Blossom';
    return `<span class="blossom${small ? ' blossom-icon' : ''}" role="img" aria-label="${label}"
      style="width:${width}px;height:${width}px" data-expression="happy"
      ${live ? 'data-blossom-live' : ''} ${spin ? 'data-idle' : ''} ${orbit ? 'data-orbit tabindex="0"' : ''}>
      <img src="${imageUrl(small ? 'icon' : 'avatar')}" alt="" width="${width}" height="${width}" draggable="false">
    </span>`;
  };
  window.blossom = face;
  window.blossomFill = () => {
    for (const el of document.querySelectorAll('[data-blossom]')) {
      if (!el.firstChild) el.innerHTML = face(el.dataset.blossom, { spin: el.hasAttribute('data-spin') });
    }
  };
  window.blossomExpression = (container, expression, volume = 0) => {
    const el = container?.querySelector('.blossom');
    if (!el || !states.has(expression)) return;
    const speech = String(Math.round(Math.max(0, Math.min(1, volume)) * 100) / 100);
    if (el.dataset.speech !== speech) el.dataset.speech = speech;
    if (el.dataset.expression !== expression) el.dataset.expression = expression;
  };

  const style = document.createElement('style');
  style.textContent = `
    .blossom{position:relative;display:block;flex:none;line-height:0;user-select:none}
    .blossom>img,.blossom>canvas{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
    .blossom[data-orbit]{cursor:grab;touch-action:none}
    .blossom[data-orbit]:active{cursor:grabbing}
    .blossom[data-orbit]:focus-visible{outline:2px solid #5cbf7a;outline-offset:2px;border-radius:22%}
    .blossom[data-ready]>img{visibility:hidden}
    .blossom:not([data-ready])>canvas{visibility:hidden}
    .blossom:not([data-ready])[data-expression="listening"],
    .blossom:not([data-ready])[data-expression="speaking"]{background:url('${imageUrl('expressions')}') 50% 0/300% 100% no-repeat}
    .blossom:not([data-ready])[data-expression="speaking"]{background-position:100% 0}
    .blossom[data-expression="listening"]>img,.blossom[data-expression="speaking"]>img{visibility:hidden}
  `;
  document.head.appendChild(style);
  window.blossomFill();
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', window.blossomFill);

  import('/static/blossom-renderer.js?v=2').then(({ createBlossomRenderer }) => {
    const avatars = new Map();
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const fullTurn = 2 * Math.PI;
    let renderer, frame = 0, lastTime = 0;

    function schedule() {
      if (!frame && !document.hidden) frame = requestAnimationFrame(render);
    }

    function render(now) {
      frame = 0;
      if (!renderer) return;
      const elapsed = Math.min(now - lastTime || 17, 45);
      lastTime = now;
      const ease = reduced.matches ? 1 : 1 - Math.exp(-elapsed / 78);
      const seconds = now / 1000;
      let animating = false;
      for (const [el, avatar] of avatars) {
        if (!avatar.visible || !el.isConnected) continue;
        const expression = el.dataset.expression;
        const idle = el.hasAttribute('data-idle') && !reduced.matches;
        const drifting = idle && !avatar.manual;
        const blink = idle && expression === 'happy'
          ? Math.max(0, 1 - Math.abs((seconds % 5.4) - 4.7) / 0.115)
          : 0;
        const speaking = expression === 'speaking';
        const volume = Number(el.dataset.speech) || 0;
        const { canvas } = avatar.context;
        const width = el.offsetWidth;
        if (!width) continue;
        const pixels = Math.min(384, Math.round(width * Math.min(2, devicePixelRatio)));
        const resized = canvas.width !== pixels;
        if (resized) {
          canvas.width = canvas.height = pixels;
          avatar.context.imageSmoothingQuality = 'high';
        }
        const targets = {
          yaw: avatar.yaw + (drifting ? 0.25 * Math.sin(seconds * 1.06) : 0),
          pitch: avatar.pitch + (drifting ? 0.09 * Math.sin(seconds * 1.44) : 0),
          lift: idle ? 0.019 * Math.sin(seconds * 2.20) : 0,
          closed: expression === 'listening' ? 1 : blink,
          opening: speaking ? (reduced.matches ? 0.85 : 0.56 + 0.44 * Math.sqrt(volume)) : 0,
        };
        let changed = resized || !el.hasAttribute('data-ready');
        for (const key of Object.keys(targets)) {
          const remaining = targets[key] - avatar.pose[key];
          if (Math.abs(remaining) > 0.002) {
            avatar.pose[key] += remaining * ease;
            changed = true;
            animating = true;
          } else if (remaining !== 0) {
            avatar.pose[key] = targets[key];
            changed = true;
          }
        }
        if (changed) {
          const renderSize = Math.min(480, Math.max(2 * width, Math.round(1.25 * pixels)));
          renderer.draw(renderSize, avatar.pose);
          avatar.context.clearRect(0, 0, canvas.width, canvas.height);
          avatar.context.drawImage(renderer.canvas, 0, 0, renderSize, renderSize, 0, 0, canvas.width, canvas.height);
          el.setAttribute('data-ready', '');
        }
        animating ||= idle;
      }
      if (animating) schedule();
    }

    const observer = new IntersectionObserver(entries => {
      for (const { target, isIntersecting } of entries) {
        const avatar = avatars.get(target);
        if (avatar) avatar.visible = isIntersecting;
      }
      schedule();
    });

    function allowOrbit(el, avatar) {
      let pointer, x, y;
      const turn = (yaw, pitch) => {
        avatar.yaw += yaw;
        avatar.pitch += pitch;
        avatar.manual = true;
        schedule();
      };
      el.addEventListener('pointerdown', event => {
        if (pointer !== undefined || event.button !== 0) return;
        pointer = event.pointerId;
        x = event.clientX;
        y = event.clientY;
        el.setPointerCapture(pointer);
      });
      el.addEventListener('pointermove', event => {
        if (pointer !== event.pointerId) return;
        turn((event.clientX - x) * 0.022, (event.clientY - y) * 0.022);
        x = event.clientX;
        y = event.clientY;
      });
      el.addEventListener('lostpointercapture', () => { pointer = undefined; });
      const turns = { ArrowLeft: [-0.28, 0], ArrowRight: [0.28, 0], ArrowUp: [0, -0.28], ArrowDown: [0, 0.28] };
      el.addEventListener('keydown', event => {
        if (turns[event.key]) {
          event.preventDefault();
          turn(...turns[event.key]);
        } else if (event.key === 'Home') {
          event.preventDefault();
          avatar.pose.yaw -= fullTurn * Math.round(avatar.pose.yaw / fullTurn);
          avatar.pose.pitch -= fullTurn * Math.round(avatar.pose.pitch / fullTurn);
          avatar.yaw = avatar.pitch = 0;
          avatar.manual = true;
          schedule();
        }
      });
    }

    function initializeRenderer() {
      try {
        renderer = createBlossomRenderer();
      } catch (error) {
        renderer = null;
        console.warn('Blossom is using its PNG avatar.', error);
      }
      if (!renderer) return;
      renderer.canvas.addEventListener('webglcontextlost', event => {
        event.preventDefault();
        renderer = null;
        for (const el of avatars.keys()) el.removeAttribute('data-ready');
      });
      renderer.canvas.addEventListener('webglcontextrestored', () => {
        initializeRenderer();
        schedule();
      });
    }

    function mount(el) {
      if (avatars.has(el)) return;
      if (renderer === undefined) initializeRenderer();
      if (!renderer) {
        el.removeAttribute('tabindex');
        el.removeAttribute('data-orbit');
        el.setAttribute('aria-label', 'Blossom');
        return;
      }
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = 1;
      canvas.setAttribute('aria-hidden', 'true');
      const avatar = {
        context: canvas.getContext('2d'),
        yaw: 0, pitch: 0, visible: false, manual: false,
        pose: { yaw: 0, pitch: 0, lift: 0, closed: 0, opening: 0 },
      };
      if (!avatar.context) return;
      avatars.set(el, avatar);
      el.appendChild(canvas);
      if (el.hasAttribute('data-orbit')) allowOrbit(el, avatar);
      observer.observe(el);
    }

    const selector = '[data-blossom-live]';
    const mutation = new MutationObserver(records => {
      for (const record of records) {
        for (const node of record.addedNodes) {
          if (node.nodeType !== Node.ELEMENT_NODE) continue;
          if (node.matches(selector) && node.isConnected) mount(node);
          for (const el of node.querySelectorAll(selector)) if (el.isConnected) mount(el);
        }
      }
      for (const el of avatars.keys()) {
        if (el.isConnected) continue;
        observer.unobserve(el);
        avatars.delete(el);
      }
      schedule();
    });
    document.querySelectorAll(selector).forEach(mount);
    mutation.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['data-expression', 'data-speech'] });
    reduced.addEventListener('change', schedule);
    document.addEventListener('visibilitychange', schedule);
  }).catch(error => console.warn('Blossom is using its PNG avatar.', error));
})();

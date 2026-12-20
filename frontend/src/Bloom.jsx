import { useLayoutEffect, useRef } from 'react';

const tau = Math.PI * 2;
const blend = (a, b, t) => a + (b - a) * t;
function smooth(start, end, value) {
  const t = Math.max(0, Math.min(1, (value - start) / (end - start)));
  return t * t * (3 - 2 * t);
}

// Draw each whorl once. Its ruffled outer edge and folded veins share the same contour.
function renderFlower(size, random) {
  const surface = document.createElement('canvas');
  surface.width = surface.height = size;
  const ctx = surface.getContext('2d');
  ctx.translate(size / 2, size / 2);
  ctx.scale(size / 1000, size / 1000);
  for (let ring = 0; ring < 10; ring++) {
    const radius = 416 * (1 - ring / 10) ** 1.12;
    const count = 24 - ring * 2;
    for (let i = 0; i < count; i++) {
      const angle = tau * (i + random() * 0.18) / count + ring * 2.4;
      const length = radius * (0.93 + random() * 0.1);
      const width = length * 4.25 / count;
      const bend = width * (random() - 0.5) * 0.8;
      const phase = random() * tau;
      const light = Math.cos(angle + 0.75);
      ctx.save();
      ctx.rotate(angle);
      ctx.translate(bend, -length);
      const edge = [];
      for (let k = 0; k <= 56; k++) {
        const t = k / 28 - 1;
        const ripple = Math.sin(10*t + phase) + 0.45*Math.cos(21*t) + 0.16*Math.sin(46*t + phase);
        edge.push([width * t, width * (0.62 * t ** 4 + 0.082 * ripple)]);
      }
      ctx.beginPath();
      ctx.moveTo(-bend, length);
      ctx.bezierCurveTo(-width*0.3, length*0.5, -width*1.14, width, ...edge[0]);
      for (const point of edge) ctx.lineTo(...point);
      ctx.bezierCurveTo(width*1.18, width, width*0.45, length*0.6, -bend, length);
      ctx.closePath();
      const shade = ctx.createLinearGradient(0, -width*0.1, 0, length*0.65);
      shade.addColorStop(0, 'hsl(39 100% ' + (67 + light*9) + '%)');
      shade.addColorStop(0.17, 'hsl(26 99% ' + (52 + light*6) + '%)');
      shade.addColorStop(0.46, '#da4609');
      shade.addColorStop(1, '#841b05');
      ctx.fillStyle = shade;
      ctx.shadowColor = '#6216039c';
      ctx.shadowBlur = size * 0.009;
      ctx.shadowOffsetY = size * 0.005;
      ctx.fill();
      ctx.shadowColor = 'transparent';
      ctx.clip();
      for (let j = 0; j < edge.length - 1; j++) {
        const [x, y] = edge[j];
        const tilt = (edge[j+1][1] - y) / width;
        ctx.fillStyle = tilt < 0 ? 'rgba(115,19,0,' + Math.min(0.34, -tilt*7) + ')' :
          'rgba(255,231,128,' + Math.min(0.36, tilt*8) + ')';
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(...edge[j+1]);
        ctx.quadraticCurveTo(x*0.92, width*1.25, -bend, length);
        ctx.quadraticCurveTo(x*0.84, width*1.25, x, y);
        ctx.fill();
      }
      ctx.beginPath();
      for (const point of edge) ctx.lineTo(...point);
      ctx.lineWidth = 1.9;
      ctx.strokeStyle = '#ffe29ea8';
      ctx.stroke();
      ctx.restore();
    }
  }
  return surface;
}

function tablePosition(id) {
  return [(id % 9 - 4) * 101, (Math.floor(id / 9) - 2) * 115];
}

// Sample the actual petal pixels so the pieces start exactly where the flower dissolves.
function fragments(surface, count, random) {
  const size = surface.width;
  const pixels = surface.getContext('2d').getImageData(0, 0, size, size).data;
  const points = [];
  for (let attempt = 0; attempt < count * 8 && points.length < count; attempt++) {
    const u = random(), v = random();
    const offset = 4 * (Math.floor(v*size)*size + Math.floor(u*size));
    if (pixels[offset+3] < 150) continue;
    const x = (u-0.5)*1000, y = (v-0.5)*1000;
    const table = points.length % 42;
    const [cx, cy] = tablePosition(table);
    const angle = random()*tau;
    const radius = 25 + random()*9;
    const drift = (random()-0.5)*0.88;
    points.push({
      x, y, tx: cx + radius*Math.cos(angle), ty: cy + radius*Math.sin(angle),
      delay: (1 - Math.hypot(x,y)/440)*0.26 + random()*0.07,
      sx: -y*drift + (random()-0.5)*135, sy: x*drift + (random()-0.5)*135,
      depth: random()*1.5 - 0.6,
      tone: pixels[offset+1] > 130 ? '#f79821' : pixels[offset+1] > 70 ? '#eb5b0a' : '#b6330e',
    });
  }
  return points;
}
function drawTables(ctx, progress, reduced) {
  const formed = smooth(0.67, 0.94, progress);
  if (!formed) return;
  const repair = smooth(1.12, 1.9, progress);
  for (let i = 0; i < 42; i++) {
    const [x,y] = tablePosition(i);
    ctx.save();
    ctx.translate(x,y);
    ctx.globalAlpha = formed * (i === 22 ? 1 - repair : 1);
    ctx.fillStyle = i === 22 ? '#bc451a' : '#164a3c';
    ctx.beginPath();
    ctx.arc(0,0,28,0,tau);
    ctx.fill();
    ctx.fillStyle = '#fffaf1';
    ctx.font = '600 19px Segoe UI, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(String(i+1),0,7);
    for (let seat = 0; seat < 10; seat++) {
      // Ten places reserved for the repair, plus ten other empty places.
      if ((i === 12 && seat % 2 === 0) || (i === 32 && seat % 2 === 1) ||
          (i < 10 && seat === 9)) continue;
      const a = tau * seat / 10;
      let px = 38*Math.cos(a), py = 38*Math.sin(a);
      ctx.fillStyle = '#497665';
      if (i === 22) {
        ctx.globalAlpha = formed;
        if (reduced) {
          ctx.globalAlpha = formed * (1 - repair);
          ctx.beginPath();
          ctx.arc(px,py,5.2,0,tau);
          ctx.fill();
          ctx.globalAlpha = formed * repair;
        }
        const t = reduced ? 1 : smooth(1.09 + seat*0.026, 1.65 + seat*0.026, progress);
        px += (seat % 2 ? 101 : -101)*t + 34*Math.sin(Math.PI*t);
        py += (seat % 2 ? 115 : -115)*t;
        ctx.fillStyle = '#cc491d';
      }
      ctx.beginPath();
      ctx.arc(px,py,5.2,0,tau);
      ctx.fill();
    }
    ctx.restore();
  }
}

export default function Bloom({ onScene, reduced }) {
  const canvas = useRef(null);
  useLayoutEffect(() => {
    const el = canvas.current;
    const ctx = el.getContext('2d');
    const root = el.closest('.story');
    let seed = 739;
    const random = () => (seed = seed * 16807 % 2147483647) / 2147483647;
    const small = el.clientWidth < 460;
    const flower = renderFlower(small ? 768 : 1200, random);
    const points = reduced ? [] : fragments(flower, small ? 3300 : 5200, random);
    let frame, lastTime, position, target, active = -1;

    function paint(p) {
      ctx.clearRect(-500,-500,1000,1000);
      if (reduced || p < 0.46) {
        ctx.globalAlpha = reduced ? 1 - smooth(0.24,0.76,p) : 1 - smooth(0.36,0.46,p);
        ctx.drawImage(flower,-500,-500,1000,1000);
        ctx.globalAlpha = 1;
        if (!reduced && p > 0) {
          const radius = Math.max(0, 500 - p*1320);
          const fade = ctx.createRadialGradient(0,0,radius,0,0,radius+105);
          fade.addColorStop(0,'transparent');
          fade.addColorStop(1,'black');
          ctx.globalCompositeOperation = 'destination-out';
          ctx.fillStyle = fade;
          ctx.fillRect(-500,-500,1000,1000);
          ctx.globalCompositeOperation = 'source-over';
        }
      }
      if (p > 0 && p < 0.95) {
        const settle = smooth(0.63,0.95,p);
        for (const dot of points) {
          const t = smooth(dot.delay + 0.06, 0.78 + dot.delay*0.48, p);
          const arc = 4*t*(1-t);
          const depth = 1 / (1 - dot.depth*arc*0.26);
          const x = (blend(dot.x,dot.tx,t) + dot.sx*arc)*depth;
          const y = (blend(dot.y,dot.ty,t) + dot.sy*arc)*depth;
          const width = (5.6 - t*2.5)*depth;
          ctx.globalAlpha = smooth(dot.delay, dot.delay+0.105,p)*(1-settle);
          ctx.fillStyle = dot.tone;
          ctx.fillRect(x,y,width,width);
        }
      }
      ctx.globalAlpha = 1;
      drawTables(ctx, reduced && p < 1 ? 0.67 + 0.27 * smooth(0.24,0.76,p) : p, reduced);
      const index = Math.round(p);
      if (active !== index) {
        active = index;
        onScene(index);
      }
      for (let i = 0; i < 3; i++) {
        const distance = p - i;
        const amount = smooth(0.22,0.78,Math.abs(distance));
        const direction = Math.sign(distance);
        root.style.setProperty('--line'+i, -direction*amount*102+'%');
      }
    }

    function tick(now) {
      frame = 0;
      const elapsed = Math.min(40, now - lastTime || 16);
      lastTime = now;
      const step = (target-position)*(1-Math.exp(-elapsed/110));
      position += Math.max(-elapsed/760,Math.min(elapsed/760,step));
      if (Math.abs(target-position) < 0.0005) position = target;
      paint(position);
      if (position !== target) frame = requestAnimationFrame(tick);
    }
    function update() {
      const distance = root.offsetHeight - root.firstElementChild.offsetHeight;
      const raw = Math.max(0, Math.min(2, -root.getBoundingClientRect().top * 2 / distance));
      target = raw;
      if (position === undefined) position = target;
      if (!frame && target !== position) {
        lastTime = performance.now();
        frame = requestAnimationFrame(tick);
      }
    }
    function resize() {
      el.width = el.height = Math.round(el.clientWidth * Math.min(devicePixelRatio, 2));
      ctx.setTransform(el.width/1000,0,0,el.height/1000,el.width/2,el.height/2);
      update();
      paint(position);
    }
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(el);
    window.addEventListener('scroll', update, {passive:true});
    window.addEventListener('resize', resize);
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
      window.removeEventListener('scroll', update);
      window.removeEventListener('resize', resize);
    };
  }, [onScene, reduced]);
  return <canvas ref={canvas} aria-hidden="true" />;
}

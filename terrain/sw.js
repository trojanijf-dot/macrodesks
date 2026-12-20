// Rapports terrain : la page s'ouvre même sans réseau (dernière version gardée).
const C='terrain-v1';
const BASE=['./','index.html','manifest.json','https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2'];
self.addEventListener('install',e=>{ e.waitUntil(caches.open(C).then(c=>Promise.allSettled(BASE.map(u=>c.add(u)))).then(()=>self.skipWaiting())); });
self.addEventListener('activate',e=>{ e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x.startsWith('terrain-')&&x!==C).map(x=>caches.delete(x)))).then(()=>self.clients.claim())); });
self.addEventListener('fetch',e=>{
  const q=e.request; if(q.method!=='GET') return;
  const u=new URL(q.url), page=u.origin===location.origin&&u.pathname.startsWith(new URL('./',location).pathname), lib=u.hostname==='cdn.jsdelivr.net';
  if(!page&&!lib) return;   // stockage en ligne : jamais en cache
  e.respondWith(fetch(q).then(r=>{ if(r.ok){ const c=r.clone(); caches.open(C).then(x=>x.put(q,c)); } return r; }).catch(()=>caches.match(q,{ignoreSearch:true}).then(r=>r||caches.match('index.html'))));
});

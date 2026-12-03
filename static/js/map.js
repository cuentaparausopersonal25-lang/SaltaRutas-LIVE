(() => {
 const el=document.getElementById('map');
 if(!el||!window.L)return;
 const map=L.map(el,{zoomControl:false,scrollWheelZoom:true}).setView([-24.8,-64.5],7);
 L.control.zoom({position:'bottomright'}).addTo(map);
 L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; OpenStreetMap contributors'}).addTo(map);
 const markers=L.layerGroup().addTo(map), search=document.getElementById('mapSearch'), status=document.getElementById('statusFilter'), type=document.getElementById('typeFilter');
 let reports=[];
 const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 function render(){
  markers.clearLayers();
  const term=(search?.value||'').trim().toLocaleLowerCase('es');
  const filtered=reports.filter(r=>(status?.value==='all'||!status||r.status===status.value)&&(type?.value==='all'||!type||r.type===type.value)&&(!term||[r.type,r.status,r.route,r.description,r.location].join(' ').toLocaleLowerCase('es').includes(term)));
  filtered.forEach(r=>{
   const verified=r.status==='Verificado', color=verified?'#32c78b':'#1687ff';
   const marker=L.circleMarker([r.lat,r.lon],{radius:9,color,weight:3,fillColor:color,fillOpacity:.75});
   const when=r.created_at?new Date(r.created_at).toLocaleString('es-AR'):'Fecha no disponible';
   marker.bindPopup('<div class="map-popup"><b>'+esc(r.type)+'</b><span class="popup-state">'+esc(r.status)+'</span><p>'+esc(r.route||r.location||'Zona no especificada')+'</p><small>'+esc(r.description)+'</small><small>Fecha del reporte: '+esc(when)+'</small><small>Origen: '+esc(r.source||'Reporte ciudadano')+'</small><p class="popup-warning">Reporte ciudadano · No es un estado oficial de ruta.</p></div>');
   markers.addLayer(marker);
  });
  const counter=document.getElementById('mapCount');
  if(counter)counter.textContent=filtered.length+' reportes visibles';
 }
 fetch('/api/reports',{headers:{'Accept':'application/json'}}).then(response=>{if(!response.ok)throw new Error('No se pudo cargar');return response.json();}).then(rows=>{
  reports=Array.isArray(rows)?rows:[];
  const types=[...new Set(reports.map(r=>r.type).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'es'));
  types.forEach(t=>{const option=document.createElement('option');option.value=t;option.textContent=t;type?.appendChild(option);});
  render();
  const bounds=reports.filter(r=>Number.isFinite(r.lat)&&Number.isFinite(r.lon)).map(r=>[r.lat,r.lon]);
  if(bounds.length>1)map.fitBounds(bounds,{padding:[30,30],maxZoom:10});
  else if(bounds.length===1)map.setView(bounds[0],10);
 }).catch(()=>{const counter=document.getElementById('mapCount');if(counter)counter.textContent='No se pudieron cargar los reportes';});
 [search,status,type].forEach(control=>control?.addEventListener('input',render));
 document.getElementById('resetMap')?.addEventListener('click',()=>{if(search)search.value='';if(status)status.value='all';if(type)type.value='all';render();map.setView([-24.8,-64.5],7);});
 const locate=document.getElementById('locate');
 locate?.addEventListener('click',()=>{
  const msg=document.getElementById('locmsg');
  if(!navigator.geolocation){msg.textContent='Este dispositivo no permite obtener ubicación.';return;}
  msg.textContent='Solicitando permiso de ubicación…';
  navigator.geolocation.getCurrentPosition(position=>{
   const {latitude,longitude}=position.coords;
   document.getElementById('lat').value=latitude;document.getElementById('lon').value=longitude;
   msg.textContent='Ubicación agregada al reporte.';
  },()=>{msg.textContent='No se pudo obtener la ubicación. Podés enviar el reporte sin GPS.';},{enableHighAccuracy:true,timeout:10000,maximumAge:60000});
 });
})();

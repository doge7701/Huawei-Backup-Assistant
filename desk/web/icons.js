const icons={
all:'<rect x="3" y="3" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="2"/><rect x="3" y="13.5" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="2"/>',
heart:'<path d="M20 5.8a5.3 5.3 0 0 0-7.5 0l-.5.6-.5-.6A5.4 5.4 0 0 0 3.7 13L12 21l8-7.8a5.3 5.3 0 0 0 0-7.4Z"/>',
live:'<circle cx="12" cy="12" r="10" stroke-dasharray="1 3"/><circle cx="12" cy="12" r="6.8"/><circle cx="12" cy="12" r="3.4" fill="currentColor" stroke="none"/>',
image:'<rect x="3" y="3" width="18" height="18" rx="4"/><circle cx="9" cy="9" r="1.6"/><path d="m3.5 17 4-4 3.5 3.5 4.4-5a1.5 1.5 0 0 1 2.2 0l3.4 4"/>',
trash:'<path d="M3 6h18M9 6V3h6v3M6 6l1 13a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-13M10 10v7m4-7v7"/>',
search:'<circle cx="10.6" cy="10.6" r="7.4"/><path d="m16 16 5 5"/>',
filter:'<path d="M3 6h9m4 0h5M3 17h4m4 0h10"/><circle cx="14" cy="6" r="2.3"/><circle cx="9" cy="17" r="2.3"/>',
calendar:'<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18M8 14h.1m4 0h.1m4 0h.1m-8 3h.1m4 0h.1"/>',
down:'<path d="m6 9 6 6 6-6"/>',up:'<path d="m5 12 7-7 7 7m-7-7v15"/>',left:'<path d="m15 5-7 7 7 7"/>',right:'<path d="m9 5 7 7-7 7"/>',
sort:'<path d="M4 6h10M4 11h7M4 16h4m10-11v15m-4-4 4 4 4-4"/>',menu:'<path d="M3 6h18M3 12h18M3 18h18"/>',x:'<path d="M5 5l14 14M5 19 19 5"/>',check:'<path d="m4 12 5 5L20 6"/>',
small:'<path d="M5 5h.01M12 5h.01M19 5h.01M5 12h.01M12 12h.01M19 12h.01M5 19h.01M12 19h.01M19 19h.01" stroke-width="4.4"/>',
large:'<rect x="3.5" y="3.5" width="17" height="17" rx="3"/>',fit:'<path d="M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5"/>',
minus:'<path d="M5 12h14"/>',plus:'<path d="M5 12h14M12 5v14"/>',info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.4"/>',
download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',play:'<path d="M7 4l13 8-13 8Z" fill="currentColor"/>',photo:'<path d="m4 18 4-4 4 4 4-5 4 5M3 6h18v15H3zM6 3h12"/>'};
icons.large=icons.all;
const ic=k=>'<svg viewBox="0 0 24 24" aria-hidden="true">'+icons[k]+'</svg>';

Object.assign(icons,{
box:'<path d="m3 7 9-5 9 5-9 5Zm0 0v10l9 5 9-5V7m-9 5v10M7.5 4.5l9 5"/>',
folder:'<path d="M2.5 7V5a2 2 0 0 1 2-2h5l2.7 3h7.3a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2ZM3 9h18"/>',
lock:'<rect x="4.5" y="10" width="15" height="11" rx="3"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/>',
safe:'<path d="m12 2 8 3v6c0 5-4 8.7-8 11-4-2.3-8-6-8-11V5Z"/><path d="m8.5 12 2.3 2.3 4.8-5"/>',
phone:'<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M10 5h4m-3 14h2"/>',
eye:'<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
eyeoff:'<path d="M3 3l18 18M9 5.4a10 10 0 0 1 3-.4c6 0 10 7 10 7a19 19 0 0 1-3 4M5.6 7.4A19 19 0 0 0 2 12s4 7 10 7a9 9 0 0 0 4.5-1.1M9 10a3 3 0 0 0 4 4"/>',
movie:'<rect x="2.5" y="5" width="13" height="14" rx="3"/><path d="m15.5 10 6-4v12l-6-4Z"/>',
audio:'<path d="M3 10v4m4-8v12m5-15v18m5-15v12m4-8v4"/>',
sms:'<path d="M21 11.4a9 9 0 0 1-9.4 8.8c-1.4 0-2.8-.3-4-.8L3 21l1.5-4.7A8.6 8.6 0 0 1 3 11.4C3 6.8 7 3 12 3s9 3.8 9 8.4Z"/><path d="M8 12h.05m4 0h.05m4 0h.05" stroke-width="2.5"/>',
call:'<path d="M7.4 3H5C3.7 3 3 4 3 5.3 3.8 13.4 10.5 20.2 18.8 21c1.3.1 2.2-.9 2.2-2.1v-2.5c0-.8-.5-1.5-1.3-1.7l-3.2-.9c-1.2-.3-1.7.5-2.8 1.8A14.8 14.8 0 0 1 8.5 10C9.9 9 10.7 8.7 10.3 7.4L9.1 4.2A1.8 1.8 0 0 0 7.4 3Z"/>',
person:'<circle cx="12" cy="7.3" r="4.1"/><path d="M4 21v-1a7 6 0 0 1 7-6h2a7 6 0 0 1 7 6v1Z"/>',
list:'<path d="M8 5h13M8 12h13M8 19h13M3 5h.1M3 12h.1M3 19h.1" stroke-width="2"/>',
file:'<path d="M5 4a2 2 0 0 1 2-2h6l6 6v12a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2Zm8-1v6h5M9 13h6m-6 4h4"/>',
arrow:'<path d="M3 12h17m-6-6 6 6-6 6"/>',
help:'<circle cx="12" cy="12" r="9.5"/><path d="M9 9a3 3 0 1 1 4.5 2.6c-1.1.7-1.5 1.2-1.5 2.4m0 3h.01"/>',
select:'<rect x="3" y="3" width="18" height="18" rx="4"/><path d="m7.5 12 3 3 6-6"/>',
clock:'<circle cx="12" cy="12" r="9.5"/><path d="M12 6v6l4 2"/>',
warn:'<path d="M10 4 2.7 18A2 2 0 0 0 4.5 21h15a2 2 0 0 0 1.8-3L14 4a2.3 2.3 0 0 0-4 0ZM12 9v4m0 4h.01"/>',
drive:'<rect x="2" y="12" width="20" height="8" rx="2"/><path d="m2.5 13 3-8a2 2 0 0 1 2-1h9a2 2 0 0 1 2 1l3 8M6 16h.1M10 16h.1"/>',
open:'<path d="M10 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5M14 3h7v7m0-7L10 14"/>'
})

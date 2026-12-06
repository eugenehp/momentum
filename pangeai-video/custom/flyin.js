show('#st .sk', 0.1); show('#st .sv', 0.2);
var sf = function(v){ return Math.round(v).toLocaleString('en-US') + " km\u00b2"; }, so = { v: 0 };
tl.to(so, { v: 188, duration: 1.4, ease: 'power3.out', onUpdate: function () { document.getElementById('sn').textContent = sf(so.v); } }, 0.35);
show('#st .sl', 0.7); show('#st .ss', 1.0);
show('#lg', 0.3); tl.fromTo('#lg .lgi', { opacity: 0, x: -12 }, { opacity: 1, x: 0, duration: 0.45, ease: O, stagger: 0.06 }, 0.45);

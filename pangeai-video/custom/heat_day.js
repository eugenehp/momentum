show('#st .sk', 0.1); show('#st .sv', 0.2);
var sf = function(v){ return v.toFixed(1) + ' K'; }, so = { v: 0 };
tl.to(so, { v: 0.6, duration: 1.4, ease: 'power3.out', onUpdate: function () { document.getElementById('sn').textContent = sf(so.v); } }, 0.35);
show('#st .sl', 0.7); show('#st .ss', 1.0);

// Astro25 UEM NBI -> decoded feed. Every NBI trap, alarm or not, as one readable line.
// History only, never triggers. Use it to find the eventId / device strings for the
// promote and suppress macros.
//   category|sev|device|entity|eventId|text
var CATEGORY_NAME = { 1: 'avc', 2: 'communication', 4: 'equipment', 6: 'object-created', 7: 'object-deleted',
                      11: 'qos', 13: 'security', 255: 'nbi-management', 256: 'informational', 257: 'management' };

function varbind(n) {
    var re = new RegExp('161\\.3\\.10\\.105\\.' + n + '\\.0\\s+type=\\d+\\s+value=(?:STRING:\\s*"(.*)"|INTEGER:\\s*(\\d+)|Gauge32:\\s*(\\d+))\\s*$', 'm');
    var m = re.exec(value);
    if (!m) return null;
    if (m[1] !== undefined) return m[1];
    return m[2] !== undefined ? m[2] : m[3];
}
function field(s) { return (s === null ? '' : s).replace(/[|\r\n]+/g, ' ').trim(); }

var category = parseInt(varbind(5), 10);
if (isNaN(category)) throw 'no nbiEventType varbind, not an NBI trap';

return [
    CATEGORY_NAME[category] || ('category-' + category),
    field(varbind(9)),
    field(varbind(8)),
    field(varbind(6)),
    field(varbind(4)),
    field(varbind(13))
].join('|');

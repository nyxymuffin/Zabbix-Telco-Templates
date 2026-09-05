// Astro25 UEM NBI -> promoted stream.
// Informational events (nbiEventType 256) that the operator has decided are real alarms,
// selected by nbiEventId against the {$ASTRO.NBI.PROMOTE.EVENTID} regex. The UEM never
// sends a Clear for these ("Transient" events), so their trigger closes on a quiet timer
// instead of tag correlation. Same output layout as the alarm stream:
//   sev|sevName|category|entity|eventId|device|entityName|text|site
var SEVERITY_NAME  = { 1: 'commfailure', 2: 'critical', 3: 'major', 4: 'minor', 5: 'warning' };
var PROMOTE_EVENTID  = /^(?:{$ASTRO.NBI.PROMOTE.EVENTID})$/;
var SUPPRESS_DEVICE  = /^(?:{$ASTRO.NBI.SUPPRESS.DEVICE})$/;
var SUPPRESS_EVENTID = /^(?:{$ASTRO.NBI.SUPPRESS.EVENTID})$/;
// Same always-dropped roll-up alarms as in alarm-stream.js.
var JUNK_TEXT = /^At least one node in this (subnet|group) is in failed state/i;

function varbind(n) {
    var re = new RegExp('161\\.3\\.10\\.105\\.' + n + '\\.0\\s+type=\\d+\\s+value=(?:STRING:\\s*"(.*)"|INTEGER:\\s*(\\d+)|Gauge32:\\s*(\\d+))\\s*$', 'm');
    var m = re.exec(value);
    if (!m) return null;
    if (m[1] !== undefined) return m[1];
    return m[2] !== undefined ? m[2] : m[3];
}
function field(s) { return (s === null ? '' : s).replace(/[|\r\n]+/g, ' ').trim(); }

var category = parseInt(varbind(5), 10);
var severity = parseInt(varbind(9), 10);
if (category !== 256) throw 'not an informational event (' + category + ')';
if (!(severity in SEVERITY_NAME)) throw 'severity ' + severity + ' is not a problem severity';
var entity     = field(varbind(6));
var eventId    = field(varbind(4));
var device     = field(varbind(8));
var entityName = field(varbind(7));
var text       = field(varbind(13));
if (entity === '') throw 'empty nbiEntityId';
if (eventId === '' || !PROMOTE_EVENTID.test(eventId)) throw 'not promoted by {$ASTRO.NBI.PROMOTE.EVENTID}';
if (device !== '' && SUPPRESS_DEVICE.test(device)) throw 'device suppressed by {$ASTRO.NBI.SUPPRESS.DEVICE}';
if (SUPPRESS_EVENTID.test(eventId)) throw 'event id suppressed by {$ASTRO.NBI.SUPPRESS.EVENTID}';
if (JUNK_TEXT.test(text)) throw 'subnet/group roll-up alarm, always suppressed';

return [
    severity,
    SEVERITY_NAME[severity],
    'promoted',
    entity,
    eventId,
    device,
    entityName,
    text,
    resolveSite(device, entityName, entity, field(varbind(10)))
].join('|');

// Astro25 UEM NBI -> alarm stream.
// Input: one raw snmptrap.fallback entry (one NBI trap). Output one line:
//   sev|sevName|category|entity|eventId|device|entityName|text|site
// Passes UEM *alarm* categories only (NBI Developers Guide MN005131A01-A Table 20:
// 2 Communication, 4 Equipment, 11 Quality-of-Service, 13 Security Violation),
// minus anything matched by the suppress macros. Everything else is discarded here.
//
// Template macros are substituted into this script verbatim by the server before it runs.
// They are used inside regex literals, anchored, so an empty macro matches nothing.
// Regex metacharacters are allowed; a forward slash is not.
var ALARM_CATEGORY = { 2: 'communication', 4: 'equipment', 11: 'qos', 13: 'security' };
var SEVERITY_NAME  = { 1: 'commfailure', 2: 'critical', 3: 'major', 4: 'minor', 5: 'warning', 6: 'clear', 7: 'info' };
// Severity override by message text: "<regex>=<sev>;<regex>=<sev>", regex is a full match,
// case-insensitive, evaluated in order, first hit wins. Lets a site-level state the UEM
// reports at Major/Warning/Info land on the Disaster trigger (=1) or act as a Clear (=6).
// Never applied to a UEM Clear (severity 6): its text quotes the previous alarm message.
// Backslashes are not available inside this macro; use . or [.] instead.
var SEVERITY_OVERRIDE = '{$ASTRO.NBI.SEVERITY.OVERRIDE}';
var SUPPRESS_DEVICE  = /^(?:{$ASTRO.NBI.SUPPRESS.DEVICE})$/;
var SUPPRESS_EVENTID = /^(?:{$ASTRO.NBI.SUPPRESS.EVENTID})$/;
// UEM subnet / group roll-up alarms ("At least one node in this subnet|group is in failed
// state") always duplicate a node alarm that is already a problem. Not documented in the UEM
// event catalog, so matched on text. Always dropped (Nyx, 2026-09-04).
var JUNK_TEXT = /^At least one node in this (subnet|group) is in failed state/i;

function varbind(n) {
    var re = new RegExp('161\\.3\\.10\\.105\\.' + n + '\\.0\\s+type=\\d+\\s+value=(?:STRING:\\s*"(.*)"|INTEGER:\\s*(\\d+)|Gauge32:\\s*(\\d+))\\s*$', 'm');
    var m = re.exec(value);
    if (!m) return null;
    if (m[1] !== undefined) return m[1];
    return m[2] !== undefined ? m[2] : m[3];
}
function field(s) { return (s === null ? '' : s).replace(/[|\r\n]+/g, ' ').trim(); }
function overrideSeverity(text, severity) {
    if (severity === 6) return 6;
    var rules = SEVERITY_OVERRIDE.split(';');
    for (var i = 0; i < rules.length; i++) {
        var eq = rules[i].lastIndexOf('=');
        if (eq <= 0) continue;
        var target = parseInt(rules[i].substring(eq + 1), 10);
        if (!(target >= 1 && target <= 6)) continue;
        if (new RegExp('^(?:' + rules[i].substring(0, eq).trim() + ')$', 'i').test(text)) return target;
    }
    return severity;
}

var category    = parseInt(varbind(5), 10);
var uemSeverity = parseInt(varbind(9), 10);
if (!(category in ALARM_CATEGORY)) throw 'not an alarm category (' + category + ')';
if (!(uemSeverity in SEVERITY_NAME)) throw 'severity ' + uemSeverity + ' is not an alarm severity';
var entity     = field(varbind(6));
var eventId    = field(varbind(4));
var device     = field(varbind(8));
var entityName = field(varbind(7));
var text       = field(varbind(13));
if (entity === '') throw 'empty nbiEntityId';
if (device !== '' && SUPPRESS_DEVICE.test(device)) throw 'device suppressed by {$ASTRO.NBI.SUPPRESS.DEVICE}';
if (eventId !== '' && SUPPRESS_EVENTID.test(eventId)) throw 'event id suppressed by {$ASTRO.NBI.SUPPRESS.EVENTID}';
if (JUNK_TEXT.test(text)) throw 'subnet/group roll-up alarm, always suppressed';
// Field 1 drives the trigger (effective severity); field 2 keeps the UEM's own severity
// name so the nbi.severity tag stays truthful. Info (7) only survives via an override.
var severity = overrideSeverity(text, uemSeverity);
if (severity === 7) throw 'severity 7 (Info) is not an alarm severity';

return [
    severity,
    SEVERITY_NAME[uemSeverity],
    ALARM_CATEGORY[category],
    entity,
    eventId,
    device,
    entityName,
    text,
    resolveSite(device, entityName, entity, field(varbind(10)))
].join('|');

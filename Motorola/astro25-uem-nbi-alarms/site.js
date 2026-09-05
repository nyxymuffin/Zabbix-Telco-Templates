// Shared site resolution, prepended to alarm-stream.js and promoted-stream.js by build.py.
//
// Resolves the site an alarm is ABOUT (not merely the device that reported it), so that a
// core device alarm such as "ZC Trunked Site Link 50.1" or "RNG Site Link 50" is tagged
// site50 like the alarms from site 50 itself. Order of precedence:
//   1. {$ASTRO.NBI.SITE.ALIASES}  "Managed Resource name=site" pairs, ';' separated, for
//      UEM friendly names that carry no site in any field (e.g. "Purdue Mtn=site50").
//   2. "site<N>" or "Site Link <N>[.x]" found in device FQDN, entity name, entity id or
//      source device                                              -> site<N>
//   3. second label of the first FQDN found anywhere in the device name
//      (z001edge01.zone1 -> zone1, "Licensing Service at ucs01.ucs" -> ucs)
//   4. trailing "at <name>" in a UEM friendly name
//      ("Motorola Call Processing Subsystem 1 at zone1" -> zone1)
//   5. "unknown"
var SITE_ALIASES = '{$ASTRO.NBI.SITE.ALIASES}';

function resolveSite(device, entityName, entityId, sourceDevice) {
    var pairs = SITE_ALIASES.split(';');
    for (var i = 0; i < pairs.length; i++) {
        var eq = pairs[i].indexOf('=');
        if (eq > 0 && pairs[i].substring(0, eq).trim() === device) return pairs[i].substring(eq + 1).trim();
    }
    var haystack = [device, entityName, entityId, sourceDevice].join(' ');
    var m = /\bsite\s*(?:link\s*)?(\d+)/i.exec(haystack);
    if (m) return 'site' + m[1];
    m = /(?:^|\s)[A-Za-z0-9-]+\.([A-Za-z][A-Za-z0-9-]*)(?:\.[A-Za-z0-9-]+)*(?=\s|$)/.exec(device);
    if (m) return m[1];
    m = /\bat\s+([A-Za-z][A-Za-z0-9-]*)\s*$/i.exec(device);
    if (m) return m[1];
    return 'unknown';
}

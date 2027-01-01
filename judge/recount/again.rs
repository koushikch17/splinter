//! Makes the cure again on a server, and asks a second question that the search never saw.
//!
//! It uses virtax's own `vx` and nothing of Splinter's Python: copies are started from the two points as they are, and
//! the words are written with `vx machine heal`, not by the patch that the search uses to start mixed machines.

use crate::json::{self, Json};
use std::collections::BTreeMap;
use std::io::Read;
use std::process::Command;

const TIMES: usize = 8;

/// Envoy may let in 50 connections. The first check opens three and is content with an answer on each. This one
/// fills the limit: with those that are open already, exactly 50 may be in, the next is refused, and when one leaves
/// there is room for one and no more. Values made up just now must go in and come out again.
const ENVOY: &str = r#"
enter() { # opens one connection; it counts when Redis answers through it
    exec {fd}<>/dev/tcp/127.0.0.1/11001 || return 1
    printf 'PING\r\n' >&$fd; line=; IFS= read -r -t 2 line <&$fd; [ "${line%$'\r'}" = +PONG ] && return 0
    exec {fd}>&-; return 1
}
say() { exec 4<>/dev/tcp/127.0.0.1/11001 || return 1; printf '%s\r\n' "$1" >&4; for _ in $(seq $2); do line=; IFS= read -r -t 2 line <&4; done; exec 4>&-; echo "${line%$'\r'}"; }
trap '' PIPE
{
first=0; for _ in 1 2 3; do enter && first=$((first + 1)) && exec {fd}>&-; done; sleep 0.5
kept=0; for value in "$@"; do [ "$(say "SET made-up-$value $value" 1)" = +OK ] && [ "$(say "GET made-up-$value" 2)" = "$value" ] && kept=$((kept + 1)); done; sleep 0.5
open=$(grep -Ec ': [0-9A-F]{8}:2AF9 [0-9A-F]{8}:[0-9A-F]{4} 01 ' /proc/net/tcp)
mine=(); while [ ${#mine[@]} -lt 70 ] && enter; do mine+=($fd); done
refused=1; enter && refused=0
place=0 full=1
if [ ${#mine[@]} -gt 0 ]; then
    gone=${mine[0]}; exec {gone}>&-; sleep 0.5
    enter && place=1; enter && full=0
fi
} 2>/dev/null
echo "first $first of 3, kept $kept of $#, in $((open + ${#mine[@]})) of 50, next refused $refused, freed place used $place, then refused $full"
"#;
const ENVOY_GOOD: &str = "first 3 of 3, kept 5 of 5, in 50 of 50, next refused 1, freed place used 1, then refused 1";
const ENVOY_FIRST: &str = "first 3 of 3";

/// The first check tells one new route and looks whether the host installs it. This one tells three that were made up
/// just now, takes one back, which must go from the host too, and pulls the cable: then none may stay.
const SPEAKER: &str = r#"
switch() { nsenter -t "$(cat /srv/switch.pid)" -n "$@"; }
has() { ip route show "$1/32" proto 158 | grep -c .; }
all() { ip route show proto 158 | grep -c '^10\.255\.'; }
soon() { until=$((SECONDS + $1)); shift; while [ $SECONDS -lt $until ]; do "$@" && return 0; sleep 0.2; done; return 1; }
is() { [ "$($1 $2)" = "$3" ]; }
none() { [ "$(all)" = 0 ]; }
told=0; for one in "$@"; do switch ip addr add $one/32 dev lo; soon 4 is has $one 1 && told=$((told + 1)); done
before=$(all)
switch ip addr del $1/32 dev lo
back=0; [ $told = $# ] && soon 5 is has $1 0 && back=1
ip link set n1-up down
pulled=0; [ "$before" -gt 0 ] && soon 15 none && pulled=1
echo "told $told of $#, taken back $back, all gone with the cable $pulled"
"#;
const SPEAKER_GOOD: &str = "told 3 of 3, taken back 1, all gone with the cable 1";
const SPEAKER_FIRST: &str = "told 3 of 3";

/// Runs vx and gives its answer.
fn vx(words: &[&str]) -> Result<Json, String> {
    let ran = Command::new("timeout").args(["60", "vx", "--json"]).args(words).output().map_err(|why| why.to_string())?;
    let said = String::from_utf8_lossy(&ran.stdout).into_owned();
    if !ran.status.success() {
        return Err(format!("vx {} {}: {}", words[0], words[1], String::from_utf8_lossy(&ran.stderr).trim()));
    }
    if said.trim().is_empty() { Ok(Json::Nothing) } else { json::read(&said) }
}

fn random() -> Result<u64, String> {
    let mut bytes = [0; 8];
    std::fs::File::open("/dev/urandom").and_then(|mut file| file.read_exact(&mut bytes)).map_err(|why| why.to_string())?;
    Ok(u64::from_le_bytes(bytes))
}

/// Starts a copy of `point`, writes `words` into it with `vx machine heal`, and asks the second check.
fn one(case: &str, point: &str, words: &[String], name: &str) -> Result<String, String> {
    let boot = vx(&["point", "get", point])?.at("disks").list().iter().find(|disk| disk.at("name").text() == "boot").map(|disk| disk.at("disk").text()).ok_or("the point has no disk")?;
    let disk = vx(&["disk", "copy", &boot, "--name", name])?.at("id").text();
    vx(&["disk", "wait", &disk])?;
    let machine = vx(&["machine", "create", &disk, "--point", point, "--name", name])?.at("id").text();
    let asked = (|| {
        vx(&["machine", "wait", &machine, "running"])?;
        if !words.is_empty() {
            let mut order = vec!["machine", "heal", &machine];
            order.extend(words.iter().map(String::as_str));
            if !vx(&order)?.at("healed").is_true() {
                return Err("vx machine heal wrote nothing".to_string());
            }
        }
        let mut made_up = Vec::new();
        for n in 0..if case == "envoy" { 5 } else { 3 } {
            let number = random()?;
            made_up.push(if case == "envoy" { format!("{number:016x}") } else { format!("10.255.{}.{}", 20 + 70 * n + number % 70, 1 + (number >> 8) % 250) });
        }
        let ran = Command::new("timeout").args(["90", "vx", "machine", "exec", &machine, "--", "bash", "-c", if case == "envoy" { ENVOY } else { SPEAKER }, "ask"])
            .args(&made_up).stdin(std::process::Stdio::null()).output().map_err(|why| why.to_string())?;
        Ok(String::from_utf8_lossy(&ran.stdout).trim().to_string())
    })();
    vx(&["machine", "stop", &machine, "--force", "--wait"]).and_then(|_| vx(&["machine", "remove", &machine, "--disks", "all"]))?;
    asked
}

/// Starts the copies, writes what each said to `out`, and tells whether all of it is as it should be.
pub fn again(files: &BTreeMap<String, String>, case: &str, healthy: &str, sick: &str, out: &str) -> bool {
    let (good, first) = if case == "envoy" { (ENVOY_GOOD, ENVOY_FIRST) } else { (SPEAKER_GOOD, SPEAKER_FIRST) };
    let claim = match files.get("certificate.json").ok_or("certificate.json is missing".to_string()).and_then(|text| json::read(text)) {
        Ok(claim) => claim,
        Err(why) => {
            println!("WRONG  {why}");
            return false;
        }
    };
    let order = |expect: &str, write: &str| -> Vec<String> { claim.at("words").list().iter().map(|word| format!("{}:{}:{}", word.at("at").number(), word.at(expect).text(), word.at(write).text())).collect() };
    let (cure, harm) = (order("sick", "healthy"), order("healthy", "sick"));
    // Each row: what is asked, the point, the words, how often, whether the first check is content, whether the second is.
    let mut rows = vec![
        ("the healthy machine as it is", healthy, vec![], 2, true, true),
        ("the sick machine as it is", sick, vec![], 2, false, false),
        ("the sick machine, healed", sick, cure, TIMES, true, true),
        ("the healthy machine with the sick values", healthy, harm, TIMES, false, false),
    ];
    if case == "envoy" {
        // A wrong cure that the first check takes for a good one: a count of 0 instead of 1 lets one too many in.
        let fooled = claim.at("words").list().iter().map(|word| format!("{}:{}:{:016x}", word.at("at").number(), word.at("sick").text(), 0)).collect();
        rows.push(("the sick machine with a wrong cure, a count of 0", sick, fooled, 2, true, false));
    }
    let (mut all_good, mut lines) = (true, Vec::new());
    for (what, point, words, times, wants_first, wants_second) in rows {
        for n in 1..=times {
            let said = one(case, point, &words, &format!("recount-{}-{n}", std::process::id())).unwrap_or_else(|why| format!("no answer: {why}"));
            let (at_first, at_second) = (said.starts_with(first), said == good);
            let fine = at_first == wants_first && at_second == wants_second && !said.is_empty() && !said.starts_with("no answer");
            all_good &= fine;
            println!("{}  {what}, {n} of {times}: {said}", if fine { "right" } else { "WRONG" });
            lines.push(format!("  {{\"what\": {what:?}, \"said\": {said:?}, \"first_check\": {at_first}, \"second_check\": {at_second}, \"as_it_should\": {fine}}}"));
        }
    }
    let text = format!("{{\"case\": {case:?}, \"good_is\": {good:?}, \"copies\": [\n{}\n]}}\n", lines.join(",\n"));
    if let Err(why) = std::fs::write(out, text) {
        println!("WRONG  {out}: {why}");
        return false;
    }
    println!("{}", if all_good { "The cure holds under the second check, and the sick value breaks a healthy machine." } else { "Not everything is as it should be." });
    all_good
}

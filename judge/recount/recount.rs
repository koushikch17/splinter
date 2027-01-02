//! Checks what Splinter says about one run, from the raw record alone. It shares no code with Splinter.
//!
//!   rustc -O recount.rs && ./recount FOLDER          reads the record in FOLDER and works the verdict out again
//!   sudo -E ./recount FOLDER again CASE H S OUT      on a server: makes the cure again with virtax alone (again.rs)
//!
//! What it reads: words.txt (each word that differs, with both values), copies.jsonl and more.jsonl (each copy of the
//! machine: what was put in and what came out), certificate.json (what Splinter claims) and heal.json (the running
//! machine). It counts for itself, and believes none of the sums. The last lines say what it cannot know.

mod again;
mod json;

use json::Json;
use std::collections::{BTreeMap, BTreeSet};

/// The differing words: address -> (sick value, healthy value).
type Words = BTreeMap<u64, (u64, u64)>;

/// One copy of the machine that was started, changed and looked at.
pub struct Copy {
    number: u64,
    part: String,
    base: String,
    put_in: BTreeSet<u64>,
    outcome: String,
    start: String,
}

/// The findings: each is a sentence, and whether it holds.
#[derive(Default)]
struct Report {
    lines: Vec<(bool, String)>,
    notes: Vec<String>,
}

impl Report {
    fn that(&mut self, holds: bool, what: &str, but: String) {
        let text = if holds { what.to_string() } else { format!("{what}: NO. {but}") };
        self.lines.push((holds, text));
    }
}

fn read_words(text: &str) -> Result<(Words, usize), String> {
    let (mut words, mut page, mut pages, mut last) = (Words::new(), 0, 0, None);
    for (n, line) in text.lines().enumerate() {
        let wrong = || format!("words.txt, line {}: {line:?} cannot be read", n + 1);
        let hex = |text: &str| u64::from_str_radix(text, 16).map_err(|_| wrong());
        let parts: Vec<&str> = line.split(' ').collect();
        match parts[..] {
            ["page", at] => {
                page = hex(at)?;
                pages += 1;
            }
            [off, sick, healthy] => {
                let (at, sick, healthy) = (page + hex(off)?, hex(sick)?, hex(healthy)?);
                if at % 8 != 0 || sick == healthy || Some(at) <= last || at / 4096 != page / 4096 {
                    return Err(format!("words.txt, line {}: {at:#x} is no word that differs, or is out of order", n + 1));
                }
                last = Some(at);
                words.insert(at, (sick, healthy));
            }
            _ => return Err(wrong()),
        }
    }
    Ok((words, pages))
}

fn read_copies(text: &str) -> Result<Vec<Copy>, String> {
    let mut copies = Vec::new();
    for (n, line) in text.lines().enumerate() {
        let one = json::read(line).map_err(|why| format!("copies, line {}: {why}", n + 1))?;
        let mut put_in = BTreeSet::new();
        for piece in one.at("take").list() {
            let (from, length) = (piece.index(0).number(), piece.index(1).number());
            put_in.extend((from..from + length).step_by(8));
        }
        copies.push(Copy {
            number: one.at("id").number(),
            part: one.at("part").text(),
            base: one.at("base").text(),
            put_in,
            outcome: one.at("outcome").text(),
            start: one.at("start_id").text(),
        });
    }
    Ok(copies)
}

/// How many of these copies there are, and how many ended as `wanted`.
fn count<'a>(copies: impl Iterator<Item = &'a Copy>, wanted: &str) -> (usize, usize) {
    copies.fold((0, 0), |(good, all), copy| (good + usize::from(copy.outcome == wanted), all + 1))
}

fn numbers(copies: &[&Copy]) -> String {
    let shown: Vec<String> = copies.iter().take(5).map(|copy| copy.number.to_string()).collect();
    format!("{} of them, such as copy {}", copies.len(), shown.join(", "))
}

/// The copies are all there, and what each says can be true.
fn copies_are_whole(report: &mut Report, name: &str, copies: &[Copy], words: &Words) {
    let (controls, asked): (Vec<&Copy>, Vec<&Copy>) = copies.iter().partition(|copy| copy.part == "control");
    let mut seen: Vec<u64> = asked.iter().map(|copy| copy.number).collect();
    seen.sort_unstable();
    let breaks: Vec<u64> = seen.windows(2).filter(|two| two[0] + 1 != two[1]).map(|two| two[0]).collect();
    report.that(breaks.is_empty(), &format!("{name}: the numbers of the copies run on without a gap, and none is there twice"), format!("Look after copy {breaks:?}"));
    let strange: Vec<&Copy> = copies.iter().filter(|copy| {
        !["healthy", "sick", "void"].contains(&copy.outcome.as_str()) || !["healthy", "sick"].contains(&copy.base.as_str())
    }).collect();
    report.that(strange.is_empty(), &format!("{name}: every copy ended healthy, sick or void"), numbers(&strange));
    let outside: Vec<&Copy> = copies.iter().filter(|copy| copy.put_in.iter().any(|at| !words.contains_key(at))).collect();
    report.that(outside.is_empty(), &format!("{name}: only words that differ were put in"), numbers(&outside));
    let plain = controls.len() == 2 && controls.iter().all(|copy| copy.put_in.is_empty() && copy.outcome == copy.base) && controls[0].base != controls[1].base;
    report.that(plain, &format!("{name}: an untouched copy of the healthy machine is healthy, and one of the sick machine is sick"), String::new());
    let start = controls.first().map(|copy| copy.start.as_str()).unwrap_or("");
    let other: Vec<&Copy> = copies.iter().filter(|copy| copy.outcome != "void" && (copy.start != start || start.is_empty())).collect();
    report.that(other.is_empty(), &format!("{name}: no copy is counted whose Linux started again (all counted ones have the start {start})"), numbers(&other));
}

/// A record may say that each named word cures alone, and that only together they are the whole change. Then the raw
/// copies must show it: each word alone always cured, and with any one of them missing no healthy machine broke.
fn each_cures_alone(report: &mut Report, alone: &[Json], cure: &BTreeSet<u64>, copies: &[&Copy]) {
    let said: BTreeSet<u64> = alone.iter().map(|one| one.at("at").number()).collect();
    report.that(said == *cure && alone.len() == cure.len() && cure.len() > 1, "the words that are said to cure alone are the named ones, and more than one", String::new());
    for one in alone {
        let at = one.at("at").number();
        let (word, others) = (BTreeSet::from([at]), cure.iter().copied().filter(|other| *other != at).collect::<BTreeSet<u64>>());
        for (name, part, base, put_in, text) in [("cure", "cure", "sick", &word, "alone cured"), ("without", "reverse", "healthy", &others, "is missing: a healthy machine stayed healthy")] {
            let counted = count(copies.iter().copied().filter(|copy| copy.part == part && copy.base == base && copy.put_in == *put_in), "healthy");
            let said = (one.at(name).index(0).number() as usize, one.at(name).index(1).number() as usize);
            report.that(said == counted && counted.0 == counted.1 && counted.1 >= 8, &format!("the word {at:#x} {text} in {} of {} copies, as said", counted.0, counted.1), format!("Said are {} of {}", said.0, said.1));
        }
    }
    // The same in every copy there is, whatever it was started for.
    let failed: Vec<&Copy> = copies.iter().copied().filter(|copy| copy.base == "sick" && copy.outcome == "sick" && !copy.put_in.is_empty() && copy.put_in.is_subset(cure)).collect();
    report.that(failed.is_empty(), "no part of the named words ever left a machine sick", numbers(&failed));
    let broke: Vec<&Copy> = copies.iter().copied().filter(|copy| copy.base == "healthy" && copy.outcome == "sick" && copy.put_in.len() < cure.len() && copy.put_in.is_subset(cure)).collect();
    report.that(broke.is_empty(), "no smaller part of the named words broke a healthy machine", numbers(&broke));
}

/// Works the verdict out from the raw files and compares it with what is claimed.
fn check(files: &BTreeMap<String, String>) -> Result<Report, String> {
    let file = |name: &str| files.get(name).ok_or(format!("{name} is missing"));
    let mut report = Report::default();
    let (words, pages) = read_words(file("words.txt")?)?;
    let copies = read_copies(file("copies.jsonl")?)?;
    let claim = json::read(file("certificate.json")?)?;
    report.that(words.len() as u64 == claim.at("differing").at("words").number() && pages as u64 == claim.at("differing").at("pages").number(),
        &format!("{} words in {pages} pages differ, as said", words.len()), claim.at("differing").show());

    // The words that are named.
    let mut cure = BTreeSet::new();
    for word in claim.at("words").list() {
        let at = word.at("at").number();
        let value = |name: &str| u64::from_str_radix(&word.at(name).text(), 16).ok();
        let (sick, healthy) = (value("sick"), value("healthy"));
        let real = words.get(&at).copied();
        report.that(real.is_some() && real.map(|two| (Some(two.0), Some(two.1))) == Some((sick, healthy)),
            &format!("the word {at:#x} differs, and holds {} in the sick machine and {} in the healthy one", word.at("sick").text(), word.at("healthy").text()),
            real.map_or("It does not differ at all".into(), |two| format!("The record has {:016x} and {:016x}", two.0, two.1)));
        cure.insert(at);
    }
    report.that(!cure.is_empty(), "at least one word is named", String::new());

    copies_are_whole(&mut report, "search and proof", &copies, &words);
    let asked: Vec<&Copy> = copies.iter().filter(|copy| copy.part != "control").collect();
    let void = count(asked.iter().copied(), "void").0;
    report.that(claim.at("trials").number() == asked.len() as u64 && claim.at("void").number() == void as u64,
        &format!("{} copies were tried, and {void} of them say nothing (void)", asked.len()), format!("Said are {} and {}", claim.at("trials").number(), claim.at("void").number()));

    // The proof, counted again from what was put into each copy, not from its label alone.
    let proof = |part: &str| -> Vec<&Copy> { asked.iter().copied().filter(|copy| copy.part == part).collect() };
    let (mut cures, mut reverse, mut random) = (proof("cure"), proof("reverse"), proof("random"));
    // Words that each cure alone had a proof of their own before, which did not hold. So of such a record only the copies
    // that got all named words count here, and the other words that were tried right after them.
    let alone = claim.at("alone").list();
    let joint = !alone.is_empty();
    if joint {
        cures.retain(|copy| copy.put_in == cure);
        reverse.retain(|copy| copy.put_in == cure);
        let last = reverse.iter().map(|copy| copy.number).max().unwrap_or(0);
        random.retain(|copy| copy.number > last && copy.number <= last + reverse.len() as u64);
    }
    let fits = |some: &[&Copy], base: &str| some.iter().all(|copy| copy.base == base && copy.put_in == cure);
    report.that(fits(&cures, "sick") && fits(&reverse, "healthy"), "each copy of the proof got the named words and nothing else", String::new());
    let good = count(cures.iter().copied(), "healthy");
    let broke = count(reverse.iter().copied(), "sick");
    let lucky = count(random.iter().copied(), "healthy");
    for (name, counted, text) in [("cure", good, "the healthy values cured"), ("reverse", broke, "the sick values broke a healthy machine"), ("random", lucky, "other words cured")] {
        let said = (claim.at("proof").at(name).index(0).number() as usize, claim.at("proof").at(name).index(1).number() as usize);
        report.that(said == counted, &format!("{text} in {} of {} copies, as said", counted.0, counted.1), format!("Said are {} of {}", said.0, said.1));
    }
    let apart = random.iter().all(|copy| copy.base == "sick" && copy.put_in.len() == cure.len() && copy.put_in.is_disjoint(&cure));
    report.that(apart, "the other words are as many as the named ones, and none of them is one of these", String::new());
    let holds = good.0 == good.1 && good.1 >= 8 && broke.0 == broke.1 && broke.1 >= 8 && lucky.0 == 0 && lucky.1 >= 8;
    let verdict = if cure.is_empty() { "not-found" } else if holds { "found" } else { "refused" };
    report.that(verdict == claim.at("verdict").text(), &format!("so the verdict is {verdict:?}, as said"), format!("Said is {:?}", claim.at("verdict").text()));

    // All other copies, those of the search and those asked only for this record: do any of them speak against it?
    let mut all: Vec<&Copy> = asked.clone();
    let more = match files.get("more.jsonl") { Some(text) => read_copies(text)?, None => Vec::new() };
    if !more.is_empty() {
        copies_are_whole(&mut report, "copies asked besides", &more, &words);
        report.that(claim.at("besides").number() == more.iter().filter(|copy| copy.part != "control").count() as u64, "as many copies were asked besides as is said", String::new());
        all.extend(more.iter().filter(|copy| copy.part != "control"));
    } else if claim.at("besides").number() != 0 {
        report.notes.push(format!("more.jsonl is not here: the {} copies asked besides were not looked at", claim.at("besides").number()));
    }
    let into_sick: Vec<&Copy> = all.iter().copied().filter(|copy| copy.base == "sick").collect();
    let came_to = |words: &BTreeSet<u64>| into_sick.iter().any(|copy| copy.part == "search" && copy.put_in == *words && copy.outcome == "healthy");
    let without: Vec<&Copy> = if joint {
        report.that(cure.iter().all(|at| came_to(&BTreeSet::from([*at]))), "the search itself came down to each of the named words", String::new());
        each_cures_alone(&mut report, alone, &cure, &all);
        into_sick.iter().copied().filter(|copy| copy.put_in.is_disjoint(&cure)).collect()
    } else {
        report.that(came_to(&cure), "the search itself came down to the named words", String::new());
        let smaller: Vec<&Copy> = into_sick.iter().copied().filter(|copy| copy.outcome == "healthy" && copy.put_in.len() < cure.len() && copy.put_in.is_subset(&cure)).collect();
        report.that(smaller.is_empty(), "no smaller part of the named words cured", numbers(&smaller));
        into_sick.iter().copied().filter(|copy| !copy.put_in.is_superset(&cure)).collect()
    };
    let others: Vec<&Copy> = without.iter().copied().filter(|copy| copy.outcome == "healthy").collect();
    let which = if joint { "got none of the named words" } else { "did not get all named words" };
    report.that(others.is_empty(), &format!("none of the {} sick copies that {which} became healthy", without.len()), numbers(&others));
    let bare: Vec<&Copy> = all.iter().copied().filter(|copy| copy.put_in == cure).collect();
    let against: Vec<&Copy> = bare.iter().copied().filter(|copy| copy.outcome == copy.base).collect();
    report.that(against.is_empty(), &format!("the named words alone never failed to turn a copy round, in {} copies", bare.len()), numbers(&against));

    if let Some(text) = files.get("heal.json") {
        heal(&mut report, &json::read(text)?, &claim);
    }
    Ok(report)
}

/// The running machine: the words written are the proven ones, and it is the same machine before and after.
fn heal(report: &mut Report, heal: &Json, claim: &Json) {
    let written: Vec<(u64, String)> = heal.at("answer").at("words").list().iter().map(|word| (word.at("at").number(), word.at("now").text())).collect();
    let proven: Vec<(u64, String)> = claim.at("words").list().iter().map(|word| (word.at("at").number(), word.at("healthy").text())).collect();
    report.that(written == proven && !written.is_empty(), "the running machine was given the proven values at the proven places", format!("{written:x?}"));
    let (before, after) = (heal.at("before"), heal.at("after"));
    report.that(before.at("health").text() == "sick" && after.at("health").text() == "healthy", "it was sick before the heal and healthy after it", String::new());
    report.that(before.at("start_id").text() == after.at("start_id").text() && !after.at("start_id").text().is_empty() && before.at("programs").text() == after.at("programs").text(),
        &format!("no program in it was restarted ({})", after.at("programs").text().trim()), format!("Before: {}", before.at("programs").text()));
    let held = heal.at("answer").at("held_us").number();
    report.that(heal.at("answer").at("healed").is_true() && held > 0, &format!("it was held still for {:.1} ms", held as f64 / 1000.0), String::new());
    for (name, asked) in heal.at("kept").pairs() {
        report.that(asked.at("before") == asked.at("after"), &format!("kept over the heal: {name}"), format!("{} became {}", asked.at("before").show(), asked.at("after").show()));
    }
}

const UNKNOWN: &str = "What this cannot know:
  - whether the files were written by a real machine. They are consistent, no more. `again`, on a server, does not need them.
  - whether the health check asks the right thing. `again` asks another one.
  - whether a copy that is void would have been cured: void copies count for nothing.
  - whether the values of the words that are not named are right, and how long each copy took.
  - whether other words, which nobody tried alone, would cure too.";

/// The whole answer as text, and whether everything held.
fn answer(files: &BTreeMap<String, String>) -> (String, bool) {
    let report = match check(files) {
        Ok(report) => report,
        Err(why) => return (format!("WRONG  The record cannot be read: {why}\n"), false),
    };
    let wrong = report.lines.iter().filter(|line| !line.0).count();
    let mut text: String = report.lines.iter().map(|(holds, line)| format!("{}  {line}\n", if *holds { "right" } else { "WRONG" })).collect();
    text += &report.notes.iter().map(|note| format!("note   {note}\n")).collect::<String>();
    text += &format!("\n{UNKNOWN}\n\n{}\n", if wrong == 0 { format!("All {} statements hold.", report.lines.len()) } else { format!("{wrong} of {} statements do not hold.", report.lines.len()) });
    (text, wrong == 0)
}

/// Reads the files of a folder; those that end in .xz are opened with xz.
fn folder(path: &str) -> BTreeMap<String, String> {
    let mut files = BTreeMap::new();
    for name in ["words.txt", "copies.jsonl", "more.jsonl", "certificate.json", "heal.json"] {
        let packed = format!("{path}/{name}.xz");
        let text = if std::path::Path::new(&packed).exists() {
            std::process::Command::new("xz").args(["-dc", &packed]).output().ok().and_then(|ran| String::from_utf8(ran.stdout).ok())
        } else {
            std::fs::read_to_string(format!("{path}/{name}")).ok()
        };
        if let Some(text) = text {
            files.insert(name.to_string(), text);
        }
    }
    files
}

#[allow(dead_code)]
fn main() {
    let words: Vec<String> = std::env::args().skip(1).collect();
    let words: Vec<&str> = words.iter().map(String::as_str).collect();
    let good = match words[..] {
        [path] => {
            let (text, good) = answer(&folder(path));
            print!("{text}");
            good
        }
        [path, "again", case, healthy, sick, out] => again::again(&folder(path), case, healthy, sick, out),
        _ => {
            eprintln!("usage: recount FOLDER [again CASE HEALTHY-POINT SICK-POINT OUT.json]");
            false
        }
    };
    std::process::exit(i32::from(!good));
}

// ---- the same checks in a browser, where the page gives the files and reads the answer ----

/// A place for `length` bytes, which the page fills.
#[no_mangle]
pub extern "C" fn room(length: usize) -> *mut u8 {
    Box::leak(vec![0u8; length].into_boxed_slice()).as_mut_ptr()
}

/// Checks files given as "NAME LENGTH\n" and then that many bytes, one after the other. The answer is a place whose
/// first 4 bytes are its length.
///
/// # Safety
/// `from` must be what `room(length)` gave.
#[no_mangle]
pub unsafe extern "C" fn check_all(from: *mut u8, length: usize) -> *const u8 {
    let given = Vec::from_raw_parts(from, length, length);
    let (mut files, mut at) = (BTreeMap::new(), 0);
    while let Some(end) = given[at..].iter().position(|byte| *byte == b'\n') {
        let head = String::from_utf8_lossy(&given[at..at + end]).into_owned();
        let (name, size) = head.split_once(' ').unwrap_or(("", "0"));
        let size: usize = size.parse().unwrap_or(0);
        at += end + 1;
        files.insert(name.to_string(), String::from_utf8_lossy(&given[at..at + size]).into_owned());
        at += size;
    }
    let text = answer(&files).0.into_bytes();
    let mut whole = (text.len() as u32).to_le_bytes().to_vec();
    whole.extend(text);
    Box::leak(whole.into_boxed_slice()).as_ptr()
}

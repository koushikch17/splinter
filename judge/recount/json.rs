//! Just enough JSON to read the record: no library is needed to build the checker.

use std::iter::Peekable;
use std::str::Chars;

#[derive(Debug, Clone, PartialEq)]
pub enum Json {
    Nothing,
    Bool(bool),
    Number(f64),
    Text(String),
    List(Vec<Json>),
    Pairs(Vec<(String, Json)>),
}

const NONE: Json = Json::Nothing;

impl Json {
    /// What is under this name; nothing when it is not there, and then no comparison with it holds.
    pub fn at(&self, name: &str) -> &Json {
        self.pairs().iter().find(|(key, _)| key == name).map_or(&NONE, |(_, value)| value)
    }

    pub fn index(&self, n: usize) -> &Json {
        self.list().get(n).unwrap_or(&NONE)
    }

    pub fn list(&self) -> &[Json] {
        if let Json::List(list) = self { list } else { &[] }
    }

    pub fn pairs(&self) -> &[(String, Json)] {
        if let Json::Pairs(pairs) = self { pairs } else { &[] }
    }

    /// A whole number; one that is missing is none that can be met by chance.
    pub fn number(&self) -> u64 {
        match self {
            Json::Number(number) if *number >= 0.0 && number.fract() == 0.0 => *number as u64,
            _ => 0xbad0_bad0_bad0,
        }
    }

    pub fn text(&self) -> String {
        if let Json::Text(text) = self { text.clone() } else { String::new() }
    }

    pub fn is_true(&self) -> bool {
        *self == Json::Bool(true)
    }

    pub fn show(&self) -> String {
        match self {
            Json::Nothing => "nothing".into(),
            Json::Bool(value) => value.to_string(),
            Json::Number(number) => number.to_string(),
            Json::Text(text) => format!("{text:?}"),
            Json::List(list) => format!("[{}]", list.iter().map(Json::show).collect::<Vec<_>>().join(", ")),
            Json::Pairs(pairs) => format!("{{{}}}", pairs.iter().map(|(key, value)| format!("{key:?}: {}", value.show())).collect::<Vec<_>>().join(", ")),
        }
    }
}

pub fn read(text: &str) -> Result<Json, String> {
    let mut left = text.chars().peekable();
    let value = value(&mut left, 0)?;
    space(&mut left);
    if left.next().is_some() { Err("there is more after the end".into()) } else { Ok(value) }
}

fn space(left: &mut Peekable<Chars>) {
    while left.next_if(|sign| sign.is_ascii_whitespace()).is_some() {}
}

fn value(left: &mut Peekable<Chars>, depth: usize) -> Result<Json, String> {
    space(left);
    if depth > 50 {
        return Err("it is nested too deep".into());
    }
    match left.peek().copied() {
        Some('{') => {
            left.next();
            let mut pairs: Vec<(String, Json)> = Vec::new();
            while !ends(left, '}', pairs.is_empty())? {
                space(left);
                let name = text(left)?;
                space(left);
                if left.next() != Some(':') {
                    return Err(format!("no ':' after {name:?}"));
                }
                if pairs.iter().any(|(other, _)| *other == name) {
                    return Err(format!("{name:?} is there twice"));
                }
                pairs.push((name, value(left, depth + 1)?));
            }
            Ok(Json::Pairs(pairs))
        }
        Some('[') => {
            left.next();
            let mut list = Vec::new();
            while !ends(left, ']', list.is_empty())? {
                list.push(value(left, depth + 1)?);
            }
            Ok(Json::List(list))
        }
        Some('"') => text(left).map(Json::Text),
        _ => {
            let mut word = String::new();
            while let Some(sign) = left.next_if(|sign| sign.is_ascii_alphanumeric() || "+-.".contains(*sign)) {
                word.push(sign);
            }
            match word.as_str() {
                "null" => Ok(Json::Nothing),
                "true" => Ok(Json::Bool(true)),
                "false" => Ok(Json::Bool(false)),
                _ => word.parse().map(Json::Number).map_err(|_| format!("{word:?} is no value")),
            }
        }
    }
}

/// Whether the list or the pairs end here; takes the comma when they do not.
fn ends(left: &mut Peekable<Chars>, close: char, first: bool) -> Result<bool, String> {
    space(left);
    match left.peek() {
        Some(sign) if *sign == close => {
            left.next();
            Ok(true)
        }
        Some(',') if !first => {
            left.next();
            Ok(false)
        }
        Some(_) if first => Ok(false),
        _ => Err(format!("a comma or {close:?} is missing")),
    }
}

fn text(left: &mut Peekable<Chars>) -> Result<String, String> {
    if left.next() != Some('"') {
        return Err("a text was expected".into());
    }
    let mut found = String::new();
    loop {
        match left.next().ok_or("a text does not end")? {
            '"' => return Ok(found),
            '\\' => match left.next().ok_or("a text does not end")? {
                'n' => found.push('\n'),
                't' => found.push('\t'),
                'r' => found.push('\r'),
                'b' | 'f' => found.push(' '),
                'u' => {
                    let digits: String = left.by_ref().take(4).collect();
                    let code = u32::from_str_radix(&digits, 16).map_err(|_| "a wrong \\u")?;
                    found.push(char::from_u32(code).unwrap_or('?'));
                }
                sign => found.push(sign),
            },
            sign => found.push(sign),
        }
    }
}

//! cs2-demo: lee una demo de CS2 con el lector de demoparser (el mismo que usa el paquete de Python
//! demoparser2) y devuelve las tablas a la app sin pasar por polars ni pyarrow.
//!
//! Uso: cs2-demo <demo.dem>   y por la entrada estándar una petición JSON:
//!   {"op": "header"}
//!   {"op": "ticks", "props": [...], "ticks": [...], "players": [...]}
//!   {"op": "event", "event": "player_death", "player": [...], "other": [...]}
//!   {"op": "events", "events": [...], "player": [...], "other": [...]}
//!   {"op": "grenades", "extra": [...]}
//!
//! Salida (binaria, por la salida estándar): una o más tablas y un 0 final (u32). Cada tabla es un u32
//! con la longitud de su cabecera JSON, la cabecera y los datos de cada columna en orden:
//!   cabecera: {"name": evento o null, "rows": n, "cols": [{"name", "t", "nulls", "len"}], "header"?: {...}}
//!   t = f32 | i32 | u32 | u64 → n valores little-endian (los nulos van a 0), y si "nulls", n bytes (1 = nulo)
//!   t = bool → n bytes (0/1), y si "nulls", n bytes más
//!   t = str → u32 con la longitud de un array JSON con los textos distintos, ese array y un i32 por fila
//!            con su posición en él (−1 = nulo)
//!   t = json → un array JSON (listas, pegatinas…; null para los nulos)
//! Las columnas son las mismas, con los mismos nombres y tipos, que daba demoparser2.
//! Si algo falla: mensaje por la salida de error y código 2.

use ahash::AHashMap;
use itertools::Itertools;
use parser::first_pass::parser_settings::{create_mmap, rm_user_friendly_names, FirstPassParser, ParserInputs};
use parser::parse_demo::{DemoOutput, Parser, ParsingMode};
use parser::second_pass::game_events::{EventField, GameEvent};
use parser::second_pass::parser_settings::create_huffman_lookup_table;
use parser::second_pass::variants::{VarVec, Variant};
use serde_json::{json, Value};
use std::io::{BufWriter, Read, Write};

enum Col {
    F32(Vec<Option<f32>>),
    I32(Vec<Option<i32>>),
    U32(Vec<Option<u32>>),
    U64(Vec<Option<u64>>),
    Bool(Vec<Option<bool>>),
    Str(Vec<Option<String>>),
    Json(Vec<Value>),
}

impl Col {
    fn len(&self) -> usize {
        match self {
            Col::F32(v) => v.len(),
            Col::I32(v) => v.len(),
            Col::U32(v) => v.len(),
            Col::U64(v) => v.len(),
            Col::Bool(v) => v.len(),
            Col::Str(v) => v.len(),
            Col::Json(v) => v.len(),
        }
    }
}

struct Table {
    name: Option<String>,
    cols: Vec<(String, Col)>,
    header: Option<Value>,
}

fn num_payload<T: Copy + Default, const N: usize>(v: &[Option<T>], to_le: fn(T) -> [u8; N]) -> (Vec<u8>, bool) {
    let mut out = Vec::with_capacity(v.len() * (N + 1));
    let mut nulls = false;
    for x in v {
        out.extend_from_slice(&to_le(x.unwrap_or_default()));
        nulls |= x.is_none();
    }
    if nulls {
        out.extend(v.iter().map(|x| x.is_none() as u8));
    }
    (out, nulls)
}

/// Textos como diccionario: u32 con la longitud del JSON de los distintos, ese JSON y un i32 por fila
/// (−1 = nulo). Así los nombres de armas, jugadores o zonas no se repiten miles de veces.
fn str_payload(v: &[Option<String>]) -> Vec<u8> {
    let mut idx: AHashMap<&str, i32> = AHashMap::default();
    let mut uniq: Vec<&str> = vec![];
    let mut codes = Vec::with_capacity(v.len() * 4);
    for s in v {
        let c = match s {
            None => -1,
            Some(s) => *idx.entry(s.as_str()).or_insert_with(|| {
                uniq.push(s.as_str());
                (uniq.len() - 1) as i32
            }),
        };
        codes.extend_from_slice(&c.to_le_bytes());
    }
    let j = serde_json::to_vec(&uniq).unwrap_or_else(|_| b"[]".to_vec());
    let mut out = Vec::with_capacity(4 + j.len() + codes.len());
    out.extend_from_slice(&(j.len() as u32).to_le_bytes());
    out.extend_from_slice(&j);
    out.extend_from_slice(&codes);
    out
}

fn write_table(w: &mut impl Write, t: &Table) -> std::io::Result<()> {
    let rows = t.cols.iter().map(|(_, c)| c.len()).max().unwrap_or(0);
    let mut metas = vec![];
    let mut payloads: Vec<Vec<u8>> = vec![];
    for (name, c) in &t.cols {
        let (tname, (bytes, nulls)) = match c {
            Col::F32(v) => ("f32", num_payload(v, f32::to_le_bytes)),
            Col::I32(v) => ("i32", num_payload(v, i32::to_le_bytes)),
            Col::U32(v) => ("u32", num_payload(v, u32::to_le_bytes)),
            Col::U64(v) => ("u64", num_payload(v, u64::to_le_bytes)),
            Col::Bool(v) => ("bool", num_payload(&v.iter().map(|x| x.map(|b| b as u8)).collect::<Vec<_>>(), u8::to_le_bytes)),
            Col::Str(v) => ("str", (str_payload(v), false)),
            Col::Json(v) => ("json", (serde_json::to_vec(v).unwrap_or_else(|_| b"[]".to_vec()), false)),
        };
        metas.push(json!({"name": name, "t": tname, "nulls": nulls, "len": bytes.len(), "rows": c.len()}));
        payloads.push(bytes);
    }
    let mut head = json!({"name": t.name, "rows": rows, "cols": metas});
    if let Some(h) = &t.header {
        head["header"] = h.clone();
    }
    let hb = serde_json::to_vec(&head)?;
    w.write_all(&(hb.len() as u32).to_le_bytes())?;
    w.write_all(&hb)?;
    for p in payloads {
        w.write_all(&p)?;
    }
    Ok(())
}

fn strs(v: &Value, k: &str) -> Vec<String> {
    v.get(k)
        .and_then(|x| x.as_array())
        .map(|a| a.iter().filter_map(|s| s.as_str().map(String::from)).collect())
        .unwrap_or_default()
}

fn real_names(wanted: &[String], map: &mut AHashMap<String, String>) -> Result<Vec<String>, String> {
    let real = rm_user_friendly_names(&wanted.to_vec()).map_err(|e| format!("{e}"))?;
    for (r, w) in real.iter().zip(wanted) {
        map.insert(r.clone(), w.clone());
    }
    Ok(real)
}

/// Columnas de una salida «por ticks» (parse_ticks / parse_grenades), como las arma demoparser2
fn prop_columns(out: DemoOutput) -> Vec<(String, Col)> {
    let mut cols = vec![];
    let mut py_cols = vec![];
    for info in out.prop_controller.prop_infos {
        let Some(col) = out.df.get(&info.id) else { continue };
        let name = info.prop_friendly_name;
        match &col.data {
            Some(VarVec::F32(d)) => cols.push((name, Col::F32(d.clone()))),
            Some(VarVec::I32(d)) => cols.push((name, Col::I32(d.clone()))),
            Some(VarVec::U64(d)) => cols.push((name, Col::U64(d.clone()))),
            Some(VarVec::U32(d)) => cols.push((name, Col::U32(d.clone()))),
            Some(VarVec::Bool(d)) => cols.push((name, Col::Bool(d.clone()))),
            Some(VarVec::String(d)) => cols.push((name, Col::Str(d.clone()))),
            Some(VarVec::StringVec(d)) => py_cols.push((name, Col::Json(d.iter().map(|s| json!(s)).collect()))),
            Some(VarVec::U64Vec(d)) => py_cols.push((name, Col::Json(d.iter().map(|s| json!(s)).collect()))),
            Some(VarVec::U32Vec(d)) => py_cols.push((name, Col::Json(d.iter().map(|s| json!(s)).collect()))),
            Some(VarVec::XYZVec(d)) => py_cols.push((name, Col::Json(d.iter().map(|s| json!(s)).collect()))),
            Some(VarVec::Stickers(d)) => py_cols.push((name, Col::Json(d.iter().map(|w| json!(w)).collect()))),
            _ => {}
        }
    }
    // demoparser2 mete cada columna «de Python» al principio (insert(0, …)): quedan en orden inverso
    py_cols.reverse();
    py_cols.extend(cols);
    py_cols
}

fn event_type(pairs: &[&EventField]) -> Result<Option<u8>, String> {
    for p in pairs {
        let t = match &p.data {
            None => continue,
            Some(Variant::Bool(_)) => 0,
            Some(Variant::F32(_)) => 1,
            Some(Variant::U32(_)) => 2,
            Some(Variant::I32(_)) => 3,
            Some(Variant::U64(_)) => 4,
            Some(Variant::String(_)) => 5,
            Some(Variant::StringVec(_)) => 6,
            Some(Variant::U64Vec(_)) | Some(Variant::U32Vec(_)) => 7, // demoparser2 trata U32Vec como U64Vec
            Some(Variant::VecXYZ(_)) => 8,
            Some(Variant::VecXY(_)) => 9,
            Some(Variant::Stickers(_)) => 10,
            Some(_) => return Err(format!("tipo de campo de evento desconocido: {}", p.name)),
        };
        return Ok(Some(t));
    }
    Ok(None)
}

/// Tabla de un evento, como series_from_event de demoparser2 (None si no hay filas)
fn event_table(name: Option<String>, events: &[&GameEvent]) -> Result<Option<Table>, String> {
    let pairs: Vec<&EventField> = events.iter().flat_map(|e| e.fields.iter()).collect();
    let per_key = pairs.iter().copied().into_group_map_by(|x| x.name.clone());
    let mut cols = vec![];
    let mut py_cols = vec![];
    let mut rows = 0;
    for (k, vals) in per_key {
        macro_rules! typed {
            ($var:ident, $col:ident) => {
                Col::$col(vals.iter().map(|p| match &p.data { Some(Variant::$var(v)) => Some(v.clone()), _ => None }).collect())
            };
        }
        let col = match event_type(&vals)? {
            None => Col::I32(vec![None; vals.len()]),
            Some(0) => typed!(Bool, Bool),
            Some(1) => typed!(F32, F32),
            Some(2) => typed!(U32, U32),
            Some(3) => typed!(I32, I32),
            Some(4) => typed!(U64, U64),
            Some(5) => Col::Str(vals.iter().map(|p| match &p.data { Some(Variant::String(v)) => Some(v.clone()), _ => None }).collect()),
            Some(t) => {
                let v: Vec<Value> = vals
                    .iter()
                    .map(|p| match (t, &p.data) {
                        (6, Some(Variant::StringVec(v))) => json!(v),
                        (7, Some(Variant::U64Vec(v))) => json!(v),
                        (8, Some(Variant::VecXYZ(v))) => json!(v),
                        (9, Some(Variant::VecXY(v))) => json!(v),
                        (10, Some(Variant::Stickers(v))) => json!(v),
                        (10, _) => json!([]),
                        _ => Value::Null,
                    })
                    .collect();
                py_cols.push((k, Col::Json(v)));
                continue;
            }
        };
        rows = rows.max(col.len());
        cols.push((k, col));
    }
    if rows == 0 {
        return Ok(None);
    }
    py_cols.reverse();
    py_cols.extend(cols);
    Ok(Some(Table { name, cols: py_cols, header: None }))
}

fn run() -> Result<Vec<Table>, String> {
    let path = std::env::args().nth(1).ok_or("falta la ruta de la demo")?;
    let mut req = String::new();
    std::io::stdin().read_to_string(&mut req).map_err(|e| e.to_string())?;
    let req: Value = serde_json::from_str(&req).map_err(|e| format!("petición no válida: {e}"))?;
    let op = req.get("op").and_then(|x| x.as_str()).unwrap_or("");
    let mmap = create_mmap(path.clone()).map_err(|e| format!("{e}. File name: {path}"))?;
    let huf = create_huffman_lookup_table();

    let mut names = AHashMap::default();
    let player = real_names(&strs(&req, if op == "ticks" { "props" } else { "player" }), &mut names)?;
    let other = real_names(&strs(&req, if op == "grenades" { "extra" } else { "other" }), &mut names)?;
    let ticks: Vec<i32> = req.get("ticks").and_then(|x| x.as_array()).map(|a| a.iter().filter_map(|t| t.as_i64().map(|t| t as i32)).collect()).unwrap_or_default();
    let players: Vec<u64> = req.get("players").and_then(|x| x.as_array()).map(|a| a.iter().filter_map(|t| t.as_u64()).collect()).unwrap_or_default();
    let events = match op {
        "event" => vec![req.get("event").and_then(|x| x.as_str()).unwrap_or("").to_string()],
        "events" => strs(&req, "events"),
        _ => vec![],
    };
    let settings = ParserInputs {
        real_name_to_og_name: names,
        wanted_players: players,
        wanted_player_props: player,
        wanted_other_props: other,
        wanted_prop_states: AHashMap::default(),
        wanted_ticks: ticks,
        wanted_events: events,
        parse_ents: op != "header",
        parse_projectiles: op == "grenades",
        parse_grenades: op == "grenades",
        parse_weapons: false,
        only_header: op != "grenades",
        list_props: false,
        only_convars: false,
        huffman_lookup_table: &huf,
        order_by_steamid: false,
        fallback_bytes: None,
    };

    if op == "header" {
        let mut fp = FirstPassParser::new(&settings);
        let h = fp.parse_header_only(&mmap).map_err(|e| format!("{e}"))?;
        let h: serde_json::Map<String, Value> = h.into_iter().map(|(k, v)| (k, Value::String(v))).collect();
        return Ok(vec![Table { name: None, cols: vec![], header: Some(Value::Object(h)) }]);
    }
    if !matches!(op, "ticks" | "grenades" | "event" | "events") {
        return Err(format!("operación desconocida: {op}"));
    }
    let mut p = Parser::new(settings, ParsingMode::Normal);
    let out = p.parse_demo(&mmap).map_err(|e| format!("{e}"))?;
    Ok(match op {
        "ticks" | "grenades" => vec![Table { name: None, cols: prop_columns(out), header: None }],
        "event" => {
            let evs: Vec<&GameEvent> = out.game_events.iter().collect();
            // sin filas, demoparser2 devuelve una lista vacía: aquí, ninguna tabla
            event_table(None, &evs).unwrap_or(None).into_iter().collect()
        }
        _ => {
            let mut tabs = vec![];
            for (k, v) in out.game_events.iter().into_group_map_by(|e| e.name.clone()) {
                if let Some(t) = event_table(Some(k), &v)? {
                    tabs.push(t);
                }
            }
            tabs
        }
    })
}

fn main() {
    match run() {
        Ok(tables) => {
            let stdout = std::io::stdout();
            let mut w = BufWriter::with_capacity(1 << 20, stdout.lock());
            for t in &tables {
                if let Err(e) = write_table(&mut w, t) {
                    eprintln!("{e}");
                    std::process::exit(2);
                }
            }
            let _ = w.write_all(&0u32.to_le_bytes());
            let _ = w.flush();
        }
        Err(e) => {
            eprintln!("{e}");
            std::process::exit(2);
        }
    }
}

// Local SDK connector test harness; resources are the existing committed study files.
// Package outside Git with build-engine-study.py. Synthetic performs no HTTP requests.
[Version = "0.1.0"]
section EngineStudy;

[DataSource.Kind = "EngineStudy"]
shared EngineStudy.Synthetic = () as table =>
let
    Config = Json.Document(Extension.Contents("study-config.json")),
    Normalize = Expression.Evaluate(Text.FromBinary(Extension.Contents("normalize.pq")), #shared),
    Input = Table.PromoteHeaders(Csv.Document(Extension.Contents("synthetic.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]), [PromoteAllScalars = true]),
    Normalized = Normalize(Input, Config, "synthetic:no-network", Config[run_id]),
    Rows = Table.ToRecords(Normalized),
    Missing = Table.SelectRows(Normalized, each [derived_is_missing]),
    ZeroInput = Table.TransformColumns(Input, {{"OBS_VALUE", each if _ = null or _ = "" then _ else "0", type nullable text}}),
    ZeroRows = Table.ToRecords(Normalize(ZeroInput, Config, "synthetic:no-network", Config[run_id])),
    WrongKey = try Table.RowCount(Normalize(Table.TransformColumns(Input, {{"TSEST", each "20", type text}}), Config, "synthetic:no-network", Config[run_id])),
    WrongPeriod = try Table.RowCount(Normalize(Table.TransformColumns(Input, {{"TIME_PERIOD", each "2025-Q3", type text}}), Config, "synthetic:no-network", Config[run_id])),
    Checks = [
        row_count = Table.RowCount(Normalized) = 2,
        populated_and_missing = Table.RowCount(Missing) = 1,
        text_preserved = Rows{0}[obs_value] = "123.45",
        missing_is_null = Rows{1}[obs_value] = null,
        status_preserved = Rows{1}[obs_status] = "M",
        unit_preserved = Rows{0}[unit_measure] = "IN",
        zero_is_text_not_null = ZeroRows{0}[obs_value] = "0" and ZeroRows{1}[obs_value] = null,
        wrong_key_rejected = WrongKey[HasError],
        wrong_period_rejected = WrongPeriod[HasError]
    ],
    Result = if List.AllTrue(Record.FieldValues(Checks)) then Table.AddColumn(Normalized, "derived_engine_checks_passed", each 9, Int64.Type) else error Error.Record("StudyAssertion", "Synthetic M checks failed", Checks)
in
    Result;

EngineStudy = [
    Authentication = [Implicit = []],
    TestConnection = (_) => {"EngineStudy.Synthetic"},
    Label = "Local synthetic study connector"
];

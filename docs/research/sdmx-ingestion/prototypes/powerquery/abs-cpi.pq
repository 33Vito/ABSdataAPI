// Create a blank query named AbsCpi and paste this expression.
// Requires PowerQueryStudy and fxNormalize queries. Default is offline synthetic mode.
let
    EnableLive = false,
    Config = PowerQueryStudy,
    Flow = Text.Combine({Config[agency_id], Config[dataflow_id], Config[dataflow_version]}, ","),
    Url = Config[base_url] & "data/" & Flow & "/" & Config[series_key] & "?" &
        Uri.BuildQueryString([startPeriod = Config[start_period], endPeriod = Config[end_period]]),
    Bounded = if List.Contains({"", "latest", "all", "*"}, Text.Lower(Config[dataflow_version])) or Config[start_period] = "" or Config[end_period] = ""
        then error "Exact version and both bounds are required" else Url,
    Input = if EnableLive
        then SDMX.Contents(Bounded, Config[display_format], Config[language])
        else Table.PromoteHeaders(Csv.Document(File.Contents(Config[study_directory] & "/synthetic.csv"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]), [PromoteAllScalars = true]),
    RunId = if EnableLive then "powerquery-live-" & DateTimeZone.ToText(DateTimeZone.FixedUtcNow(), "yyyyMMddTHHmmssZ") else Config[run_id],
    Normalized = fxNormalize(Input, Config, Bounded, RunId),
    Populated = Table.RowCount(Table.SelectRows(Normalized, each not [derived_is_missing])),
    Missing = Table.RowCount(Table.SelectRows(Normalized, each [derived_is_missing])),
    SyntheticCheck = if not EnableLive and (Populated <> 1 or Missing <> 1) then error "Synthetic missing-value check failed" else Normalized
in
    SyntheticCheck

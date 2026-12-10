// Create a blank query named fxNormalize and paste this function.
// Proposed study code: neither this function nor its callers ran in an M engine.
(Input as table, Config as record, RequestUrl as text, RunId as text) as table =>
let
    Required = List.Combine({Config[dimensions], {"DATAFLOW", "TIME_PERIOD", "OBS_VALUE", "OBS_STATUS", "UNIT_MEASURE", "BASE_PERIOD"}}),
    CheckedColumns = if Table.HasColumns(Input, Required) then Input else error "Missing required SDMX columns",
    Rows = Table.ToRecords(CheckedColumns),
    ExpectedFlow = Config[agency_id] & ":" & Config[dataflow_id] & "(" & Config[dataflow_version] & ")",
    KeyOf = (Row as record) as text => Text.Combine(List.Transform(Config[dimensions], (Name) => Text.From(Record.Field(Row, Name))), "."),
    Wrong = List.Select(Rows, each [DATAFLOW] <> ExpectedFlow or KeyOf(_) <> Config[series_key] or not List.Contains(Config[expected_periods], [TIME_PERIOD])),
    Periods = List.Transform(Rows, each [TIME_PERIOD]),
    ValidRows = if List.Count(Wrong) <> 0 then error "Wrong flow, key or period"
        else if List.Count(Periods) <> List.Count(List.Distinct(Periods)) then error "Duplicate observation"
        else if not List.IsEmpty(List.Difference(Config[expected_periods], Periods)) then error "Missing expected quarter"
        else Rows,
    Output = List.Transform(ValidRows, (Row) => Record.Combine({Row, [
        agency_id = Config[agency_id], dataflow_id = Config[dataflow_id],
        dataflow_version = Config[dataflow_version], series_key = KeyOf(Row),
        time_period = Row[TIME_PERIOD], obs_value_raw = Row[OBS_VALUE],
        obs_value = if Row[OBS_VALUE] = null or Row[OBS_VALUE] = "" then null else Text.From(Row[OBS_VALUE]),
        obs_status = Row[OBS_STATUS], unit_measure = Row[UNIT_MEASURE],
        base_period = Row[BASE_PERIOD], base_period_status = Config[base_period_status],
        run_id = RunId, source_release = Config[source_release], source_vintage = Config[source_vintage],
        request_url = RequestUrl,
        derived_is_missing = Row[OBS_VALUE] = null or Row[OBS_VALUE] = ""
    ]})),
    Result = Table.FromRecords(Output)
in
    Result

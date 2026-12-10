// Create a blank query named PowerQueryStudy and paste this expression.
// Change StudyDirectory to the local directory containing this study's files.
let
    StudyDirectory = "/Users/yanjunliu/orca/workspaces/ABSdataAPI/research-SDMX-ingestion-powerquery/docs/research/sdmx-ingestion/prototypes/powerquery",
    Config = Json.Document(File.Contents(StudyDirectory & "/study-config.json"))
in
    Record.AddField(Config, "study_directory", StudyDirectory)

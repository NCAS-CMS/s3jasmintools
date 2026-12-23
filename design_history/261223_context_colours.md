# Alias and bucket colours

Interactive s3j-managed text uses cyan for endpoint aliases and magenta for
bucket names, leaving other text in the terminal's default colour.
The user chose ANSI escapes without a new dependency.

Colour is enabled only on the output stream's terminal and is disabled by a
nonempty `NO_COLOR` environment variable.
Pipes, JSON, and text passed directly from s5cmd are not modified for colour.
Names that are not present in the existing output are not added solely to
display colour.

import Lake
open Lake DSL
package titanskies where
lean_lib Titanskies where
@[default_target]
lean_exe titanskies_lean where
  root := `Main

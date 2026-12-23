import Lake
open Lake DSL
package titanskies where
lean_lib Titanskies where
@[default_target]
lean_exe titanskies_lean where
  root := `Main
lean_exe titanskies_landsat where
  root := `LandsatMain
lean_exe titanskies_viirs where
  root := `ViirsMain
lean_exe titanskies_imerg where
  root := `ImergMain
lean_exe titanskies_glm where
  root := `GlmMain
lean_exe titanskies_rrqpe where
  root := `RrqpeMain
lean_exe titanskies_sentinel2 where
  root := `Sentinel2Main
lean_exe titanskies_baker where
  root := `BakerMain
lean_exe titanskies_exact_fire where
  root := `ExactFire
lean_lib RainRules where
lean_lib FireBounds where

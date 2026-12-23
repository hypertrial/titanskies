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
lean_exe titanskies_source412 where
  root := `Source412
lean_exe titanskies_triples where
  root := `Source412Triples

lean_exe station_audit where
  root := `StationAudit

lean_exe station_order where
  root := `StationOrder

lean_exe world_order where
  root := `WorldOrder

lean_exe trace_412 where
  root := `Trace412

lean_exe boundary_412 where
  root := `Boundary412

lean_lib Sigma412 where

lean_exe sigma_412 where
  root := `Sigma412

lean_lib SigmaOverlap where

lean_lib WorldSigma where

lean_lib SigmaIndependent where

lean_lib Source412Evidence where

lean_lib WindEvidence where

lean_lib CorrectionEvidence where

lean_lib GdasEvidence where

lean_lib DecisionEvidence where

lean_lib TimingEvidence where

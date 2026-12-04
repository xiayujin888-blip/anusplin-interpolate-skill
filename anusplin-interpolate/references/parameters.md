# Parameters and current assumptions

## Runtime defaults

| Parameter | Default | Reason |
|---|---:|---|
| `profile` | `balanced` | Use a practical runtime default for unattended requests |
| `fast` cap | 2000 | Trial runs and large layer collections |
| `balanced` cap | 4500 | Close to the supplied successful China example |
| `quality` cap | unset | Preserve all valid cells with an explicit runtime warning |
| `fast` knots | 20%, max 800 | Trial runs |
| `balanced` knots | one-third, max 1500 | Default legacy SPLINB fit |
| `quality` knots | 50%, max 2500 | Higher-complexity fit with runtime warning |
| `min_points` | 100 | Guard against accidental sparse or non-overlapping inputs |
| `workers` | 1 | Avoid oversubscribing long, memory-intensive ANUSPLIN runs |
| `variable_type` | `generic` | Avoid applying precipitation rules to other variables |

## Supplied configuration sequence

The existing project uses:

1. `selnot.exe` with configuration 1 to select knots and write `.not`/`.rej`;
2. `splinb.exe` with configuration 2 to fit the surface and write `.sur`/`.out`;
3. `lapgrd.exe` with configuration 3 to evaluate the surface with a DEM and write `.grd`.

The supplied templates hard-code China bounds, a 0.01-degree grid, 4600 records, approximately 4600 knots, and a fixed DEM. Because the example has only 4535 usable records, it effectively uses every record as a knot. The generator must derive bounds, record counts, a smaller profile-based knot count, format widths, DEM path, target resolution, row width, and output paths from the manifest.

## Scientific validation

The supplied `samples_4interp.xls` contains 4543 points on an exact 0.25-degree grid. The matching example DAT contains 4535 rows after layer-specific missing values are removed. This supports treating every valid source cell as a pseudo-observation, not assuming a random 4500-point sample.

The user reports about two hours per layer near this point count. Treat that as a local empirical warning, not a linear performance model. For many layers, report the potentially very long total runtime before starting.

For finer inputs, the best point budget depends on spatial heterogeneity, source resolution, missing data, variable, and hardware. Benchmark a representative layer using several budgets and compare independent holdout RMSE/MAE, spatial residual patterns, runtime, and memory. Generalized cross-validation from the fit is useful but should not be the only validation evidence.


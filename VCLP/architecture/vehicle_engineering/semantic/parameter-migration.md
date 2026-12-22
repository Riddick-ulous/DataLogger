# Parameter and unit migration contract — VE-WP00 proposal

Scope: representative files decoded at afa9f8a0e540b7373e5c339d98a2bef4362e25a8; actual data arrays not copied. 19 files inspected, 17 ordinary MAT metadata decodes, two partial with unsupported objects. All twelve vehicle presets were examined. The modern GUI producer evidence is in [GUI parameter evidence](gui-parameter-evidence.json). Fields and dimensions below are evidence, not an approved import API.

| Legacy field/family | Source unit or evidence | Canonical quantity and migration |
|---|---|---|
| h_cog, x_cog, x_va, wheelbase, track_f/r | mm, GUI save path and labels | m, multiply 1e-3; derive a=(x_cog-x_va) and b=L-a only after raw validation; transform legacy origin separately |
| track | older scalar field | track front/rear required; duplicate only by explicit owner-approved migration, not automatic |
| h_rc_f/r | mm inferred from geometry and roll equations; exact producer path unresolved | m after explicit schema mapping; no silent zero |
| KinematicPointsFront/Rear | 17×3 in DEFAULT | named hardpoint IDs, axle, reference frame and m; mapping not yet established |
| m_ges, m_driver, m_ballast | kg labels/solver | mass kg; define inclusion semantics before combining (avoid double-counting driver) |
| m_ph | setup percent used by roll calculation; sim.m_ph geometry fraction separately | derived rear fraction or explicit measured mass distribution; reconcile inconsistency |
| thetaV_X/Y/Z, J_Tire | legacy inertia fields | kg·m² only after unit provenance, positive/PSD inertia; component ownership |
| p_L, t_L, R_L | Pa, °C, gas constant | Pa, K (+273.15), J/(kg K); rho = p/(R T), no bar multiplication |
| p_Tire, camber | Pa, deg in active solver | Pa, rad; camber sign via tire adapter |
| LMUX/LMUY/LXAL/LYKA/RBX3 | tire scaling coefficients | dimensionless per variant where verified; preserve original coefficient identity |
| brakeBias_setup | percent with -1 sentinel | tagged mode AUTO or fixed front fraction in [0,1]; no percent sentinel in numerical model |
| n_max, idleRPM, n_shift/n_downshift, engine_param[:,1] | rpm | rad/s × pi/30, typed curve axes; torque unit Nm from solver; map axes not integer array index |
| engine_param[:,2] / motor maps | torque and efficiency, source arrays | Nm and dimensionless efficiency; separate per-motor/aggregate identities, monotonic axis checks |
| i_param, i_P, z_chaindrive/z_sprocket | ratios/counts | dimensionless signed ratio input speed/output speed, topology enum; no gearbox distinct from empty required data |
| c_l/c_w/c_d_DRS/c_l_DRS, aero_pv | legacy coefficient signs and front fraction | signed force/moment or explicit positive downforce/drag magnitudes; normalized aero distribution, coefficient reference area |
| capacity_cell | modern mAh, older representative values inconsistent | C = mAh × 3.6 only for explicitly identified current schema; older values blocked until unit known |
| nZellen_Reihe/Parallel | integer topology | Ns, Np >0; group capacity C, OCV V, loss/energy J separate |
| Voltage_inter, discharge map, M_eff_inter | array-based index conventions, full files not decoded here | map descriptor with units, axes, strides/layout, reference temperature, interpolation and bounds, rights |
| Track[:,1:5] | x,y,z,s,R [m], confirmed by loader | explicit reference frame, signed curvature 1/m, arc length m, start/end topology; source radius separate |
| startingParameters | nested struct incl. GUI handles, sensitivity and run config | immutable experiment definition; GUI handles removed by adapter, typed sweep bindings and model configuration |

## Schema classification and admission

All four presets per TY19, TY20 and TY22 match the name/class/shape metadata of their respective schema groups (61/59/59 top-level variables). DEFAULT has 71 metadata entries including unsupported payloads. Matching schema does not prove equal values or units. Old schema lacks modern split track, RC and additional tire fields; TY20/TY22 also lack brakeBias_setup in inspected files. Gearbox vector shapes differ (TY19 5x1, TY20 4x1, TY22 and DEFAULT empty). Do not use name as schema version alone: fingerprint names, types, shapes, format and required variant; version adapter with explicit field map, optional/default provenance and migration report. Unknown required field, nonfinite value, unresolved unit or ambiguous topology => BLOCKED, never inferred from plausible magnitude. Canonical setup stores user parameters and immutable derived snapshot with dependency graph; all sweep overrides applied before resolving derived values. Data source includes original blob, schema version, transform revision, unit, license classification and author/owner. The inspected corrected-discharge array has 2000 entries; the historical solver uses a 1500-index cap. This proves neither a physical current axis nor an appropriate interpolation limit. Map interpolation domain and array layout must be independently tested; FL07 bounded 64x64 and validates full table per call; no change to FL or Calibration. Host maps may be large, RT map admission separately bounded and measured. Importer must be explicit allowlist; object/opaque payloads not executed or auto-converted; no external file paths resolved implicitly. Rights-cleared fixture only for shared test. Keep source dataset read-only and preserve raw bytes outside public repo when authorized.

Independent tests: schema fingerprint stability, unit round trip, missing required vs optional field, empty gear on fixed-ratio mode, opaque object rejection, signed/unsigned track migration, sweep dependency invalidation, array ordering, interpolation/extrapolation and invalid metadata, Ns/Np capacity/voltage balance. All proposed; not executable product tests in this increment.

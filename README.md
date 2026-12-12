# stripline-daq

Synthesizable Verilog that turns digitised waveforms from eight silicon strips into one time-ordered stream of hits, and a simulation that asks what the readout itself does to the quantity a polarimeter is built to measure.

A carbon polarimeter counts recoil nuclei on the left and right of the beam while the beam's spin alternates, and reads the polarisation off a left-right asymmetry of about a percent. While a strip is busy with one hit it is blind to the next. The arm with more hits is blind more often, so it loses more, and the asymmetry shrinks as the rate grows. This has happened in practice: the [AGS polarimeter paper](https://pos.sissa.it/182/053/pdf) derives the effect and corrects for it, and the RHIC [p-carbon status talk of May 2011](https://www.phenix.bnl.gov/WWW/publish/shura/RSC/2011/2011-05-06_Run11Summary/pC_6May2011.pdf) names rate dependence as the main problem of Run 9.

**Question.** At what hit rate does this readout bias the asymmetry, and does accounting for its own dead time remove the bias?

Everything here is simulated. No detector data are used, the logic has never been loaded into an FPGA, and the project has no connection to any laboratory or collaboration.

## Answer

With RHIC-like bunches, 105 ns apart with alternating spin, the raw asymmetry is 1% low at **0.13 MHz** of triggers per strip. For scale, the RHIC system was quoted at up to 7 × 10⁶ carbon events per second ([IPAC 2015](https://proceedings.jacow.org/IPAC2015/papers/mopty011.pdf)); over the 72 strips of the earlier detector that is about 0.1 MHz each.

Accounting for dead time helps only if it is done the right way, and only up to a point:

1. **One live-time number per strip does nothing.** It corrects the rate and cancels out of the asymmetry exactly. The blue and orange markers below coincide.
2. **Live time recorded by position in the spin pattern removes the dead-time bias.** That moves the 1% point to about 0.44 MHz.
3. **What is left is pile-up, not dead time.** Two particles closer than about 35 ns merge into one hit with the wrong energy, and no live-time counter sees that. Give the recorded hits their true energies and the remaining slope is zero within errors.

![Measured over true asymmetry against trigger rate, for four bunch structures](figures/bias.svg)

<!-- onset -->
| Beam | raw, % per MHz | scalar live time | by spin phase | by phase, no pile-up error | raw bias hits 1% at (MHz) | corrected, 1% at (MHz) |
| --- | --- | --- | --- | --- | --- | --- |
| 105 ns bunches, + − | 7.4 ± 0.5 | 7.4 ± 0.5 | 2.2 ± 0.5 | 0.1 ± 0.3 | 0.13 ± 0.01 | 0.44 ± 0.10 |
| 10 ns bunches, + − | 1.3 ± 0.6 | 1.3 ± 0.6 | 1.3 ± 0.6 | 0.0 ± 0.3 | 0.77 ± 0.36 | 0.79 ± 0.38 |
| 10 ns bunches, 4+ 4− | 1.2 ± 0.5 | 1.2 ± 0.5 | 1.6 ± 0.5 | -0.1 ± 0.2 | 0.87 ± 0.37 | 0.62 ± 0.19 |
| 10 ns bunches, 16+ 16− | 5.2 ± 0.5 | 5.2 ± 0.5 | 1.3 ± 0.5 | 0.3 ± 0.3 | 0.19 ± 0.02 | 0.79 ± 0.34 |
<!-- /onset -->

Each entry in the first four columns is the fraction of the asymmetry lost per MHz of triggers per strip, fitted up to 1 MHz with the zero-rate value left free. 1% is the accuracy that [arXiv:2510.10794](https://arxiv.org/abs/2510.10794) sets as the goal for hadron polarimetry. Uncertainties are statistical. At 10 ns most fitted slopes are only two to four times their error, so read those rates as rough.

At 10 ns spacing, the EIC case, the spin pattern decides. A hit blocks its strip for about 80 ns, which is eight bunches:

- **Spin flips every bunch.** Both spins lose the same live time and the dead-time bias cancels by itself; correcting for it changes nothing. A hit put in the neighbouring bunch now has the wrong spin, so timing matters instead: the asymmetry is about 1% low even at zero rate, and pile-up takes over above 1 MHz.
- **Sixteen bunches of each spin.** The blocks outlast the dead time and the bias comes back, at about two thirds of its RHIC size.
- **Four and four.** The raw result is slightly *better* than the corrected one. Here dead time happens to push the asymmetry up and pile-up pulls it down. Correcting one uncovers the other.

## How a hit moves through the logic

```
            one per strip                                                     shared
adc ─► baseline ─► trigger ─► 10-sample window ─► divider ─► FIFO ─► time_merge ─► valid/ready out
          │           │        peak, crossing      5-bit       │
          │           │        times, pile-up      fraction    └─ full: refuse, count, file by spin phase
          │           └─ every clock it could have fired: live[phase]++
          └─ learns only from quiet samples; forces itself to re-learn if frozen for 4096
```

One ADC sample per strip per clock. A hit is 72 bits: strip, 32-bit time, 12-bit height, a leading-edge and a constant-fraction time in 1/32 sample, and flags for saturation and pile-up. `phase` is the position of the sample within the beam's spin pattern, which the logic counts but does not interpret.

Three kinds of loss are kept apart, because they need different corrections:

- **Dead time.** The strip is busy. Invisible as hits, so it is measured as time: a 64-bin histogram of the clocks on which a trigger would have been accepted.
- **Dropped hits.** The FIFO was full because the link was slow. Counted one by one and filed by spin phase.
- **Pile-up.** A second particle on top of the first. If the signal dips and rises again it is flagged or counted. If not, nothing in the logic can know, and that is what limits the result.

## What the correction can and cannot do

<!-- high_rate -->
| Beam | edge, raw | edge + walk table, raw | CFD, raw | edge + walk, by phase | CFD, by phase | true energy and time, by phase |
| --- | --- | --- | --- | --- | --- | --- |
| 105 ns bunches, + − | 0.847 ± 0.003 | 0.845 ± 0.004 | 0.843 ± 0.004 | 0.949 ± 0.003 | 0.947 ± 0.003 | 0.998 ± 0.002 |
| 10 ns bunches, + − | 0.900 ± 0.005 | 0.931 ± 0.004 | 0.934 ± 0.005 | 0.931 ± 0.004 | 0.935 ± 0.005 | 1.001 ± 0.003 |
| 10 ns bunches, 4+ 4− | 0.962 ± 0.004 | 0.969 ± 0.004 | 0.968 ± 0.004 | 0.960 ± 0.004 | 0.959 ± 0.004 | 1.000 ± 0.002 |
| 10 ns bunches, 16+ 16− | 0.893 ± 0.004 | 0.895 ± 0.004 | 0.894 ± 0.004 | 0.971 ± 0.004 | 0.970 ± 0.004 | 0.996 ± 0.003 |
<!-- /high_rate -->

These are the 2 MHz points of the scan, as the ratio of measured to true asymmetry, where "true" means a perfect readout of the same simulated particles. In the last column each recorded hit is given the true energy and time of the particle behind it, while the RTL still decides which particles were recorded. It is a diagnosis, not something an experiment could do.

The blind spot is wide. Two pulses of 40 ns width on one strip, both inside the energy window:

<!-- pairs -->
| Gap (ns) | merged unseen | one hit, flagged | one hit, second counted | two hits |
| --- | --- | --- | --- | --- |
| 20 | 100% | 0% | 0% | 0% |
| 30 | 99% | 1% | 0% | 0% |
| 35 | 45% | 55% | 0% | 0% |
| 40 | 6% | 94% | 0% | 0% |
| 50 | 0% | 92% | 8% | 0% |
| 60 | 0% | 4% | 96% | 0% |
| 70 | 0% | 0% | 28% | 72% |
| 80 | 0% | 0% | 0% | 100% |
| 100 | 0% | 0% | 0% | 100% |
<!-- /pairs -->

![Fate of two particles on one strip against their separation](figures/pulse_pairs.svg)

### Check against a published formula

The AGS paper gives the measured polarisation as P(1 − 2kr)/(1 − kr) for r triggers per strip per bunch, and estimates k as 1 − ρ/2, with ρ the share of triggers that are good. The simulation was not fitted to it.

<!-- formula -->
| MHz per strip | r per bunch | (1 - 2kr)/(1 - kr), k = 0.80 | measured through the RTL |
| --- | --- | --- | --- |
| 0.2 | 0.021 | 0.983 | 0.983 ± 0.003 |
| 0.5 | 0.053 | 0.956 | 0.961 ± 0.002 |
| 1 | 0.105 | 0.908 | 0.924 ± 0.003 |
| 2 | 0.210 | 0.798 | 0.845 ± 0.004 |
| 4 | 0.420 | 0.494 | 0.690 ± 0.005 |
<!-- /formula -->

The two agree at low rate and part above 1 MHz, where the formula, a first-order expansion, is out of its range. The slope fitted up to 1 MHz corresponds to k = 0.71 here against 0.80 from the estimate; the paper quotes its own k to about ± 0.1.

## Design choices compared

**Leading edge or constant fraction.** A fixed threshold fires later on small pulses. That can be calibrated away with a table of delay against height, or avoided by timing on a fixed fraction of the pulse.

<!-- timing -->
| Timing | walk, smallest to largest pulses (ns) | spread in the 400–900 keV window (ns) | off by more than 5 ns | same, isolated hits |
| --- | --- | --- | --- | --- |
| leading edge, one offset | 16.4 | 2.19 | 4.03% | 3.66% |
| leading edge + walk table | 0.5 | 0.99 | 0.56% | 0.14% |
| constant fraction, one offset | 0.0 | 0.98 | 0.49% | 0.08% |
<!-- /timing -->

![Time error and spread against pulse height](figures/timing.svg)

The two good options are equally accurate where it counts. Constant fraction gets there without a calibration table and holds up better on small pulses; the table-corrected edge needs less logic. The uncorrected edge is not an option at 10 ns: with alternating spins it loses 8% of the asymmetry at the lowest rate in the scan.

**Buffer depth.** At 2 MHz per strip, on identical particles:

<!-- buffers -->
| Beam | Link | lost, depth 4 | depth 16 | depth 64 | asymmetry at depth 4, raw | by phase |
| --- | --- | --- | --- | --- | --- | --- |
| 105 ns bunches, + − | free | 0.00% | 0.00% | 0.00% | 0.841 ± 0.004 | 0.947 ± 0.004 |
| 105 ns bunches, + − | steady, 1 word / 12 clk | 0.00% | 0.00% | 0.00% | 0.841 ± 0.004 | 0.947 ± 0.004 |
| 105 ns bunches, + − | steady, 1 word / 16 clk | 10.41% | 10.38% | 10.29% | 0.854 ± 0.006 | 0.946 ± 0.006 |
| 105 ns bunches, + − | stall 2 us of every 20 | 0.51% | 0.00% | 0.00% | 0.842 ± 0.005 | 0.947 ± 0.004 |
| 105 ns bunches, + − | stall 10 us of every 100 | 7.21% | 1.01% | 0.00% | 0.840 ± 0.005 | 0.947 ± 0.005 |
| 10 ns bunches, 16+ 16− | free | 0.00% | 0.00% | 0.00% | 0.897 ± 0.007 | 0.974 ± 0.008 |
| 10 ns bunches, 16+ 16− | steady, 1 word / 12 clk | 0.00% | 0.00% | 0.00% | 0.897 ± 0.007 | 0.974 ± 0.008 |
| 10 ns bunches, 16+ 16− | steady, 1 word / 16 clk | 9.09% | 9.06% | 8.98% | 0.909 ± 0.009 | 0.976 ± 0.009 |
| 10 ns bunches, 16+ 16− | stall 2 us of every 20 | 0.41% | 0.00% | 0.00% | 0.896 ± 0.007 | 0.973 ± 0.008 |
| 10 ns bunches, 16+ 16− | stall 10 us of every 100 | 7.18% | 0.93% | 0.00% | 0.900 ± 0.008 | 0.977 ± 0.008 |
<!-- /buffers -->

Depth buys tolerance of bursts. It does nothing against a link that is too slow on average: 4 entries or 64, the excess is lost. Unlike dead time, these losses do not bias the asymmetry within errors, because the queue remembers many spin periods and so treats both spins alike.

**Resources and speed.** Yosys 0.71 and nextpnr-ecp5, Lattice ECP5-45, speed grade 8, eight strips. These are the tools' post-route estimates.

<!-- synthesis -->
| Timing logic | FIFO depth | LUT4 | FF | carry (CCU2C) | LUT RAM (DPR16X4) | block RAM | fmax, 3 seeds (MHz) | 200 MHz met |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| leading edge | 16 | 6320 | 8062 | 2764 | 656 | 0 | 190 / 184 / 169 | no |
| constant fraction | 16 | 6720 | 9114 | 2898 | 656 | 0 | 170 / 184 / 175 | no |
| constant fraction | 4 | 6632 | 9066 | 2844 | 656 | 0 | 181 / 150 / 156 | no |
| constant fraction | 64 | 8386 | 9162 | 2960 | 1088 | 0 | 138 / 150 / 158 | no |
<!-- /synthesis -->

**No variant reaches the 200 MHz sample clock this design assumes.** The physics results above therefore describe logic that has not been shown to run at their own sampling rate on this part. What misses is ordinary comparators whose signals spend most of the clock period on wires, and the result moves by up to about 30 MHz with the placement seed. A faster device, a slower ADC or two samples per clock would each solve it; none has been tried.

The comparison is still useful. Constant fraction costs about 1,050 more flip-flops than the bare leading edge over eight strips. Going from 16 to 64 FIFO entries costs a quarter more of the device's logic cells and slows the design, for tolerance of bursts only. Sixteen looks right unless the link is known to pause for 10 µs or more.

## Why I believe the logic

- **An independent reference.** `stripline/refmodel.py` is written from the specification and works on whole recordings with slices and searches. The RTL is a state machine that sees one sample at a time. They must agree on every bit of every hit, every counter and every histogram bin.
- **Conservation where no reference can help.** Which hits a full FIFO drops depends on exact timing, so `stripline/check.py` checks instead that every hit the reference expects either comes out, in order, or is in the drop counter under the right spin phase.
- **Random inputs, fixed seeds.** `stripline/stimulus.py` makes pulses, spikes, pedestal jumps, dead and railed inputs, random thresholds and stalling links from one integer. The tests also fail if the seeds stop reaching drops, saturation, re-locking and the rest.
- **Two simulators.** Icarus Verilog and the C++ that Yosys generates from the same RTL print identical transcripts.
- **Broken on purpose.** `tests/mutate.py` makes 19 one-line changes to the RTL and requires the checks to object to each.
- **Cases worked by hand.** `tests/test_by_hand.py` checks the reference itself against arithmetic done on paper.

Things these checks found:

- The pedestal settled four counts low. Reference and RTL agreed perfectly, because the mistake was in the specification: with 8 fractional bits and a 2¹⁰-sample time constant, every error under four counts was rounded to nothing. A hand-worked test caught it.
- The merger waited for late hits, and no test could make that matter. Every strip takes the same number of clocks from trigger to FIFO, so there are no late hits. The waiting logic was deleted.
- Constant-fraction timing at first put more hits in the wrong bunch than the table-corrected edge. I blamed pile-up; isolated hits showed the same outliers. The search was armed at 2.4 times the noise, so noise ahead of the pulse set it off. It is now armed at 4, and the timing table uses a seed not looked at before the change.

## Assumptions

Cited values are marked in `stripline/physics.py` next to the source. From the RHIC papers: 40 ns pulses, 18 cm flight path, 400–900 keV window, dead-layer loss, 106 ns spacing (105 here), alternating spins, 1.5 ns bunches. From arXiv:2510.10794: about 10 ns spacing at the EIC.

Assumed, with no source: 200 MS/s sampling, 15 keV of white noise, the shape of the recoil spectrum, the prompt background's energies, a purity of 0.4, 0.2 ns EIC bunches, and **every EIC spin pattern**. The study uses an asymmetry of 0.2 instead of a realistic 0.01, so that a few hundred thousand hits per point are enough; the relative loss depends on the asymmetry only in second order. The analysing power is constant, although in reality it falls with energy, so a bias in the measured energy would do more harm than shown here.

The simulation does not distinguish a proton beam from a ³He beam: only the recoil carbon enters. ³He break-up and other inelastic background are not modelled. Nor are target energy loss, gain drift, crosstalk between strips or electronic pickup.

## Running it

Needs Python 3.14, a C++17 compiler, make and Icarus Verilog.

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
make test        # co-simulation, hand-worked cases, physics checks
make mutants     # break the RTL and watch the checks fail
make results     # regenerate the simulation results, figures/ and the tables above (about 25 minutes on two cores)
make syn         # synthesis, place and route (about an hour)
```

`.github/workflows/ci.yml` runs the tests, the mutants and one synthesis (constant fraction, 16 entries) on Linux. It does not rerun the physics scans.

```
rtl/        the design                    tb/, sim/   Icarus bench, compiled-model driver
syn/        place and route               stripline/  reference, stimulus, physics, analysis
tests/      pytest and the mutation run   results/    every number above
```

## Sources

- I. Nakagawa et al., RHIC pC polarimeter paper, [draft of 23 May 2008](https://www4.rcf.bnl.gov/~cnipol/Documentations/Files/NIM_080523.pdf): detector, pulse width, readout, dead-layer correction.
- A. Poblaguev et al., *Polarimetry at the AGS*, [PoS(PSTP 2013)053](https://pos.sissa.it/182/053/pdf): rate correction, square-root formula.
- H. Huang et al., [IPAC2015 MOPTY011](https://proceedings.jacow.org/IPAC2015/papers/mopty011.pdf): operating experience, rates.
- G. Atoian et al., [arXiv:2510.10794](https://arxiv.org/abs/2510.10794): EIC bunch spacing and accuracy goal.

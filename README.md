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
<!-- /onset -->

Each entry in the first four columns is the fraction of the asymmetry lost per MHz of triggers per strip, fitted up to 1 MHz with the zero-rate value left free. 1% is the accuracy that [arXiv:2510.10794](https://arxiv.org/abs/2510.10794) sets as the goal for hadron polarimetry. Uncertainties are statistical.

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
<!-- /high_rate -->

This is the 2 MHz column of the scan, as the ratio of measured to true asymmetry, where "true" means a perfect readout of the same simulated particles. In the last column each recorded hit is given the true energy and time of the particle behind it, while the RTL still decides which particles were recorded. It is a diagnosis, not something an experiment could do.

The blind spot is wide. Two pulses of 40 ns width on one strip, both inside the energy window:

<!-- pairs -->
<!-- /pairs -->

![Fate of two particles on one strip against their separation](figures/pulse_pairs.svg)

### Check against a published formula

The AGS paper gives the measured polarisation as P(1 − 2kr)/(1 − kr) for r triggers per strip per bunch, and estimates k as 1 − ρ/2, with ρ the share of triggers that are good. The simulation was not fitted to it.

<!-- formula -->
<!-- /formula -->

The two agree at low rate and part above 1 MHz, where the formula, a first-order expansion, is out of its range. The slope fitted up to 1 MHz corresponds to k = 0.71 here against 0.80 from the estimate; the paper quotes its own k to about ± 0.1.

## Design choices compared

**Leading edge or constant fraction.** A fixed threshold fires later on small pulses. That can be calibrated away with a table of delay against height, or avoided by timing on a fixed fraction of the pulse.

<!-- timing -->
<!-- /timing -->

![Time error and spread against pulse height](figures/timing.svg)

The two good options are equally accurate where it counts. Constant fraction gets there without a calibration table and holds up better on small pulses; the table-corrected edge needs less logic. The uncorrected edge is not an option at 10 ns: with alternating spins it loses 8% of the asymmetry at the lowest rate in the scan.

**Buffer depth.** At 2 MHz per strip, on identical particles:

<!-- buffers -->
<!-- /buffers -->

Depth buys tolerance of bursts. It does nothing against a link that is too slow on average: 4 entries or 64, the excess is lost. Unlike dead time, these losses do not bias the asymmetry within errors, because the queue remembers many spin periods and so treats both spins alike.

**Resources and speed.** Yosys 0.71 and nextpnr-ecp5, Lattice ECP5-45, speed grade 8, eight strips. These are the tools' post-route estimates.

<!-- synthesis -->
<!-- /synthesis -->

SYNTH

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
- Constant-fraction timing at first put 1.4% of hits in the wrong bunch, twice as many as the table-corrected edge. I blamed pile-up; isolated hits showed the same outliers. The search was armed at 2.4 times the noise, so noise ahead of the pulse set it off. It is now armed at 4, and the timing table uses a seed not looked at before the change. The 1.4% came from that earlier version and is not in the results files.

## Assumptions

Cited values are marked in `stripline/physics.py` next to the source. From the RHIC papers: 40 ns pulses, 18 cm flight path, 400–900 keV window, dead-layer loss, 106 ns spacing (105 here), alternating spins, 1.5 ns bunches. From arXiv:2510.10794: about 10 ns spacing at the EIC.

Assumed, with no source: 200 MS/s sampling, 15 keV of white noise, the shape of the recoil spectrum, the prompt background's energies, a purity of 0.4, 0.2 ns EIC bunches, and **every EIC spin pattern**. The study uses an asymmetry of 0.2 instead of a realistic 0.01, so that a few hundred thousand hits per point are enough; the relative loss depends on the asymmetry only in second order. The analysing power is constant, although in reality it falls with energy, so a bias in the measured energy would do more harm than shown here.

The beam here is protons or ³He alike: only the recoil carbon enters. ³He break-up and other inelastic background are not modelled. Nor are target energy loss, gain drift, crosstalk between strips or electronic pickup.

## Running it

Needs Python 3.14, a C++17 compiler, make and Icarus Verilog.

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
make test        # co-simulation, hand-worked cases, physics checks
make mutants     # break the RTL and watch the checks fail
make results     # regenerate results/, figures/ and the tables above (about 25 minutes on two cores)
make syn         # synthesis, place and route (about 25 minutes)
```

`.github/workflows/ci.yml` runs the tests, the mutants and one synthesis on Linux. It has not run yet: this repository has never been pushed.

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

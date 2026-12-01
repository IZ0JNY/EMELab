### How the tab measures

The RSP1A sends EMELab the IQ samples of the IF (2 MHz around SDRconnect's centre). EMELab splits them into blocks, computes the spectrum with the FFT and adds up the power of the bins inside the **measurement band** (the orange zone). One reading is the average of all the spectra collected during the **integration time**. Y is the ratio of the power on the source (Sun or Moon) to the power on cold sky, with the same band and the same parameters. Averages are always taken in linear power, never in dB.

The noise of one reading follows the radiometer equation: **σ ≈ 4.34 / √(B·τ) dB**, with B the band in Hz and τ the time in seconds. For example, 100 kHz for 1 s gives 0.014 dB. In practice gain drift and LNA temperature dominate, so the tab judges a reading against the **wanted precision**, not against the theoretical σ.

### Parameters

- **Measurement bandwidth**: how many kHz of noise are added up. Wider means steadier (σ falls with √B), but it must stay in a flat zone with no carriers. Typical values: 50–300 kHz.
- **Band centre**: where you measure inside the IF. You can also pick it with a click or a drag on the spectrum, and it always stays inside the transverter's IF.
- **Integration time**: seconds averaged for each reading. Longer means less noise, but a drift shows up later. 1 s is usually enough.
- **Moving average**: average of the last N readings, only for the chart and the instant value. Y always uses the raw readings.
- **FFT points**: spectrum resolution (RBW = sample rate / points). With more points each spur takes fewer bins, so the filter removes it with less band lost. 4096 over 2 MHz gives about 490 Hz.
- **Exclusion around 0 Hz**: removes the SDR's DC residue, that is the centre of the RSP1A, the grey strip. That is not sky noise.
- **Spur filter**: in every reading it drops the bins that are more than the **threshold** (dB) above the band median: birdies, carriers, the EME signal itself. The power is computed on the bins left.
- **Notch**: frequencies always excluded, for example a fixed spur inside the band. Add one with a right click on the spectrum (another right click on the red strip removes it) or type it in the field.
- **Wanted precision on Y**: a guided reading is judged "steady" when the drift between the first and second half, and the uncertainty of the mean, are below half of this value.

### FFT windows

Before the FFT each block is multiplied by a window, so that a strong signal does not "spread" into the nearby bins. EMELab normalises every window so that all of them give the same level on white noise: the window changes how spurs look, not the noise level.

- **Blackman-Harris** (recommended): side lobes at −92 dB. A spur stays narrow and does not lift the floor around it, so the spur filter removes it well.
- **Hann**: side lobes at −31 dB, slightly narrower peak. Good when there are no strong signals in the band.
- **Hamming**: like Hann, lower near side lobes (−43 dB) but tails that fall off slowly. Rarely needed.
- **Flat-top**: exact amplitude of a carrier, but wide peaks. Not useful for noise.
- **Rectangular**: no window. A spur pollutes many bins around it. Only for comparison.

### Integration methods

- **Continuum (power integral)**: mean of all the bins in the band, after the spur filter and notches. It is the "true" total-noise measurement, like SDR Console's Continuum mode. Use it when the band is clean.
- **Median of the bins (robust)**: takes the median of the bins instead of the mean and corrects it with the median/mean ratio of noise (Gamma distribution). It ignores by itself spurs that cover less than half of the band, even without the filter.
- **Lowest 25 % of the bins (very robust)**: mean of the lowest quarter of the bins. The absolute level comes out lower, but it is the same on cold sky and source, so Y does not change. Use it when the band is full of interference.

On a clean band the three methods give the same Y within a few hundredths of a dB. If they differ a lot, something in the band is not noise.

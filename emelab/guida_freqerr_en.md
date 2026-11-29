##### 1. Where the error comes from: your chain

```
GPSDO Leo Bodnar mini ── 10 MHz ──┬──► Kuhne transverters 10G5 / 24G3 / 47G2 (local oscillator, LO)
                                  │        10368 = 10224 + 144 · 24048 = 23904 + 144 · 47088 = 46944 + 144
                                  └──► IC-9700 at 144 MHz (IF, REF IN 10 MHz)
WSJT-X ── CAT ──► IC-9700 (SQ6EMM firmware, transverter mode OFF: the offset is added by WSJT-X / EMELab)
```

The error you hear on the dial is the sum of two parts:

- **Transverter LO**: a relative error of its reference is multiplied with the frequency. 1 ppb at 10224 MHz is 10 Hz, at 23904 MHz 24 Hz, at 46944 MHz 47 Hz. With the LO locked to the GPSDO this part is practically zero.
- **IF radio (IC-9700)**: the same error in Hz on every band. The IC-9700 internal TCXO is specified at ±0.5 ppm, up to ±72 Hz at 144 MHz (assumed, from the manual); with the GPSDO 10 MHz on REF IN it goes to zero.

That is why the tab splits the error across the bands: **a part constant in Hz = IC-9700**, **a part growing with frequency = transverter LOs**. It needs at least two bands with a few stations.

##### 2. How the tab estimates it (assumed)

Every Q65 decode in ALL.TXT has DF, the audio frequency of the signal. If you and the partner use CFOM (Constant Frequency On Moon) each removes the Doppler of its own leg, and DF should be the preset's Rx frequency (1000 Hz at 10 GHz, 700 Hz at 24 GHz). What is left is the partner's error plus yours. Over many different stations the partners' errors average out and the median is yours. It is an estimate: if many partners are off in the same direction, it is wrong. Reference stations (beacons, stations you know are on frequency) give a separate, safer estimate.

The chart «against the Doppler of your leg» is a check: if the points rise or fall with the Doppler, the Doppler was not corrected as the assumptions say (for example Doppler tracking off).

**Echoes** do not show the reference error: Tx and Rx use the same one, so it cancels. They show whether Tx and Rx are on the same frequency and whether the Doppler is computed right.

##### 3. How to really measure it

1. **IC-9700 alone**: set the GPSDO to 144.000 MHz (or use a generator locked to the GPSDO), attenuate a lot (about −100 dBm at the input), transverter off, dial 143.999 USB. The carrier must be at 1000 Hz. Record a WAV and measure it in the section above. The WSJT-X **FreqCal** mode does the same measurement.
2. **The whole chain**: a GPSDO harmonic that lands exactly on the band frequency (the tab proposes the combinations, e.g. 648 MHz × 16 = 10368 MHz). A Schottky diode or a comb generator near the feed, dial 1 kHz below, record and measure. Note: while the GPSDO gives 648 MHz it does not give 10 MHz to the other equipment; you measure the chain without reference, useful to know how much it drifts on its own.
3. **A GPS-locked EME beacon**: if you decode it, add it to the reference stations. Check its frequency and whether it corrects Doppler on its website before using it (assumed).
4. **Warm-up**: measure cold and after 30–60 minutes. The «Warm-up» chart does the same with the decodes of your sessions.

##### 4. How to improve it

1. **Lock the IC-9700 to the GPSDO**: 10 MHz into the rear REF IN connector (check level and setting in the manual). The part constant in Hz disappears.
2. **Lock the transverter LO to the same 10 MHz**, if your Kuhne model has the external reference input; check the lock LED or indication. With one GPSDO you need a splitter with several outputs: check that each unit gets the level it asks for.
3. **If you cannot lock**: let the station warm up before operating, keep the transverter at a stable temperature, and correct the residual error with the WSJT-X offset (table above). Check again at every change of season.
4. **Check with a direct measurement** (WAV) after every change, and see in this tab whether the estimated error of the next sessions goes towards zero.
5. **GPSDO check**: in the 🛰️ GPSDO tab the PLL and satellite status; an unlocked GPSDO gives errors of several Hz at 24 GHz.

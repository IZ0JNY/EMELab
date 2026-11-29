##### 1. Da dove viene l'errore: la tua catena

```
GPSDO Leo Bodnar mini ── 10 MHz ──┬──► transverter Kuhne 10G5 / 24G3 / 47G2 (oscillatore locale, LO)
                                  │        10368 = 10224 + 144 · 24048 = 23904 + 144 · 47088 = 46944 + 144
                                  └──► IC-9700 a 144 MHz (media frequenza, REF IN 10 MHz)
WSJT-X ── CAT ──► IC-9700 (firmware SQ6EMM, modo transverter OFF: l'offset lo aggiungono WSJT-X / EMELab)
```

L'errore che senti sul dial è la somma di due parti:

- **LO del transverter**: un errore relativo del suo riferimento si moltiplica con la frequenza. 1 ppb a 10224 MHz sono 10 Hz, a 23904 MHz 24 Hz, a 46944 MHz 47 Hz. Se il LO è agganciato al GPSDO questa parte è praticamente zero.
- **Radio della media frequenza (IC-9700)**: lo stesso errore in Hz su tutte le bande. Il TCXO interno dell'IC-9700 è dato per ±0,5 ppm, cioè fino a ±72 Hz a 144 MHz (presunto, dal manuale); con il 10 MHz del GPSDO su REF IN scende a zero.

Per questo la scheda divide l'errore fra le bande: **una parte costante in Hz = IC-9700**, **una parte che cresce con la frequenza = LO dei transverter**. Servono almeno due bande con qualche stazione.

##### 2. Come lo stima la scheda (presunto)

Ogni decodifica Q65 in ALL.TXT ha il DF, la frequenza audio del segnale. Se tu e il corrispondente usate CFOM (Constant Frequency On Moon) ognuno toglie il Doppler della propria tratta, e il DF dovrebbe essere la frequenza Rx del preset (1000 Hz a 10 GHz, 700 Hz a 24 GHz). Quello che resta è l'errore del corrispondente più il tuo. Su molte stazioni diverse gli errori dei corrispondenti si compensano e la mediana è il tuo. È una stima: se molti corrispondenti sono fuori nello stesso verso, sbaglia. Le stazioni di riferimento (beacon, stazioni che sai essere in frequenza) danno una stima a parte più sicura.

Il grafico «contro il Doppler della tua tratta» è un controllo: se i punti salgono o scendono con il Doppler, il Doppler non era corretto come dicono le ipotesi (per esempio Doppler tracking spento).

Gli **echi** non mostrano l'errore del riferimento: Tx e Rx usano lo stesso, quindi si cancella. Servono a vedere se Tx e Rx sono sulla stessa frequenza e se il Doppler è calcolato bene.

##### 3. Come misurarlo davvero

1. **Solo l'IC-9700**: imposta il GPSDO a 144,000 MHz (o usa un generatore agganciato al GPSDO), attenua molto (−100 dBm circa all'ingresso), transverter spento, dial 143,999 USB. La portante deve stare a 1000 Hz. Registra un WAV e misuralo nella sezione qui sopra. In alternativa il modo **FreqCal** di WSJT-X fa la stessa misura.
2. **Tutta la catena**: un'armonica del GPSDO che cade esattamente sulla frequenza della banda (la scheda propone le combinazioni, per esempio 648 MHz × 16 = 10368 MHz). Un diodo Schottky o un generatore a pettine vicino all'illuminatore, il dial 1 kHz sotto, registra e misura. Attenzione: mentre il GPSDO dà 648 MHz non dà il 10 MHz agli altri apparati; misuri così la catena senza riferimento, utile per sapere quanto deriva da sola.
3. **Un beacon EME agganciato al GPS**: se lo decodifichi, mettilo fra le stazioni di riferimento. Controlla la sua frequenza e se corregge il Doppler sul suo sito prima di usarlo (presunto).
4. **Riscaldamento**: misura a freddo e dopo 30–60 minuti. Il grafico «Riscaldamento» fa la stessa cosa con le decodifiche delle sessioni.

##### 4. Come migliorarlo

1. **Aggancia l'IC-9700 al GPSDO**: 10 MHz sul connettore REF IN posteriore (controlla livello e impostazione nel manuale). La parte costante in Hz sparisce.
2. **Aggancia il LO dei transverter allo stesso 10 MHz**, se il tuo modello Kuhne ha l'ingresso di riferimento esterno; controlla il LED o l'indicazione di aggancio. Con un solo GPSDO serve un divisore (splitter) a più uscite: verifica che ogni apparato riceva il livello che chiede.
3. **Se non puoi agganciare**: lascia scaldare la stazione prima di operare, tieni il transverter in un ambiente a temperatura stabile, e correggi l'errore residuo con l'offset di WSJT-X (tabella qui sopra). Ricontrolla dopo ogni cambio di stagione.
4. **Ricontrolla con una misura diretta** (WAV) dopo ogni modifica, e guarda in questa scheda se l'errore stimato delle sessioni successive va verso zero.
5. **Controllo del GPSDO**: nella scheda 🛰️ GPSDO lo stato del PLL e dei satelliti; un GPSDO non agganciato dà errori di parecchi Hz a 24 GHz.

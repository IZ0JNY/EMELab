### Come misura la scheda

L'RSP1A manda a EMELab i campioni IQ dell'IF (2 MHz attorno al centro di SDRconnect). EMELab li divide in blocchi, ne calcola lo spettro con la FFT e somma la potenza dei bin che cadono nella **banda di misura** (la zona arancione). Una lettura è la media di tutti gli spettri raccolti nel **tempo di integrazione**. Y è il rapporto tra la potenza sulla sorgente (Sole o Luna) e quella sul cielo freddo, con la stessa banda e gli stessi parametri. Le medie si fanno sempre in potenza lineare, mai in dB.

Il rumore di una lettura segue l'equazione del radiometro: **σ ≈ 4.34 / √(B·τ) dB**, con B la banda in Hz e τ il tempo in secondi. Per esempio 100 kHz per 1 s danno 0.014 dB. Nella pratica comandano la deriva del guadagno e la temperatura dell'LNA, e per questo la scheda giudica la lettura con la **precisione voluta** e non con il σ teorico.

### Parametri

- **Larghezza di banda di misura**: quanti kHz di rumore si sommano. Più larga vuol dire più stabile (σ scende con √B), ma deve restare in una zona piatta e senza portanti. Valori tipici: 50–300 kHz.
- **Centro della banda**: dove misuri dentro l'IF. Si sceglie anche con un clic o un trascinamento sullo spettro, e resta sempre dentro l'IF del transverter.
- **Tempo di integrazione**: secondi mediati per ogni lettura. Più lungo vuol dire meno rumore, ma una deriva si vede tardi. 1 s va bene quasi sempre.
- **Media mobile**: media delle ultime N letture, solo per il grafico e il valore istantaneo. Y usa sempre le letture grezze.
- **Punti FFT**: risoluzione dello spettro (RBW = campionamento / punti). Con più punti ogni spuria occupa meno bin e il filtro la toglie perdendo meno banda. 4096 su 2 MHz danno circa 490 Hz.
- **Esclusione attorno a 0 Hz**: toglie il residuo di DC dell'SDR, cioè il centro dell'RSP1A, la fascia grigia. Quello non è rumore del cielo.
- **Filtro spurie**: in ogni lettura scarta i bin che superano la mediana della banda di più della **soglia** (dB): birdie, portanti, il segnale EME stesso. La potenza si calcola sui bin rimasti.
- **Notch**: frequenze escluse sempre, per esempio una spuria fissa dentro la banda. Si aggiungono con un clic destro sullo spettro (un altro clic destro sulla striscia rossa la toglie) oppure si scrivono nel campo.
- **Precisione voluta su Y**: la lettura guidata è giudicata «ferma» se la deriva tra la prima e la seconda metà, e l'incertezza della media, stanno sotto metà di questo valore.

### Finestre FFT

Prima della FFT ogni blocco viene moltiplicato per una finestra, per non far «spandere» un segnale forte sui bin vicini. EMELab normalizza ogni finestra in modo che sul rumore bianco tutte diano lo stesso livello: la finestra cambia come si vedono le spurie, non il livello del rumore.

- **Blackman-Harris** (consigliata): lobi laterali a −92 dB. Una spuria resta stretta e non alza il fondo vicino, così il filtro spurie la toglie bene.
- **Hann**: lobi a −31 dB, picco un po' più stretto. Va bene se nella banda non ci sono segnali forti.
- **Hamming**: simile a Hann, lobi vicini più bassi (−43 dB) ma code che scendono poco. Raramente serve.
- **Flat-top**: misura esatta dell'ampiezza di una portante, ma picchi larghi. Per il rumore non serve.
- **Rettangolare**: nessuna finestra. Una spuria sporca molti bin attorno. Solo per confronto.

### Metodi di integrazione

- **Continuum (integrale della potenza)**: media di tutti i bin della banda, dopo filtro spurie e notch. È la misura «vera» del rumore totale, come il modo Continuum di SDR Console. Usala quando la banda è pulita.
- **Mediana dei bin (robusta)**: prende la mediana dei bin invece della media e la corregge con il rapporto mediana/media del rumore (distribuzione Gamma). Ignora da sola le spurie che occupano meno di metà della banda, anche senza filtro.
- **25 % dei bin più bassi (molto robusta)**: media del quarto più basso dei bin. Il livello assoluto risulta più basso, ma è uguale su cielo freddo e sorgente e quindi Y non cambia. Serve quando la banda è piena di disturbi.

Su una banda pulita i tre metodi danno lo stesso Y entro pochi centesimi di dB. Se differiscono molto, nella banda c'è qualcosa che non è rumore.

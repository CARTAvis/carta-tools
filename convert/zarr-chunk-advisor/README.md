# zarr-chunk-advisor

A single HTML page that suggests a Zarr v3 chunk and shard shape for a 3D cube. Use it at
<https://cartavis.org/carta-tools/zarr-chunk-advisor.html>, or open `zarr-chunk-advisor.html` in a
browser; it needs no server and no install. The `pages` workflow publishes it from `main`.

The page scores chunk shapes for two reads: a full xy plane, and the spectrum (z-profile) of a small
xy region. Each chunk length is a power of two or the whole axis. Only chunks within the size window
(1 to 8 MiB by default) are scored, and the xy shape stays within 4 times the image's aspect ratio.
With "Square xy chunk", x and y share one length, up to the shorter axis. A cube smaller than the
window is one chunk. The cost model adds a latency per chunk to the bytes read divided by the decode
bandwidth. It also shows the same cube as an uncompressed FITS file for comparison.

The latency per chunk decides the answer. Measure one chunk read (I/O and decompression) on the
target storage and enter it, instead of relying on the presets.

Three presets are measured: a Mac mini's SSD, a workstation's NVMe and Lustre. They are fitted to
the cold plane reads in carta-zarr's
[chunk-size report](https://github.com/CARTAvis/carta-zarr/blob/dev/docs/measurements/chunk-size.md).
On those machines the decode bandwidth, the uncompressed MiB a second that reading and decompressing
yield, is set by the CPU, not by the disk. The model fits their planes to within 4 to 8%. The default
chunk minimum of 1 MiB is the smallest size measured there.

A spectrum decodes slower than a plane for the same bytes, and more so in larger chunks; the cause is
not known. Without a correction the model predicts spectra 1.5 times too fast at the median, and 1
to 2.3 times for most layouts. That made it pick a layout up to 21% slower than the best when the
spectrum weighs twice the plane. The spectrum factor multiplies the bytes of a spectrum to correct
this. Fitted to the same report it is 1.37 on the Mac, 1.22 on the NVMe workstation and 1.95 on
Lustre, and 1.5 elsewhere. With it the model's spectrum error falls from 46% to 19% at the median,
and its pick is the measured best, or within 0.3% of it, for every cube with the spectrum weighing
half, as much as, or twice the plane. Short spectra, such as 32 channels, still read up to 5 times
slower than predicted.

A link can fill the form: any field named in the query string takes that value, and the others keep
the last visit's or the default. For example, `zarr-chunk-advisor.html?lat=0.63&bw=2300&threads=4`
sets the latency per chunk, the decode rate and the I/O threads. A data type can be named, as in
`dtype=float64`, and the check boxes take `1` or `0`. "Copy a link to these settings" writes a link
with every field.

The page prints the chosen layout as zarr-python and TensorStore code. To use it with
[fits2zarr](../fits2zarr), put z on the frequency axis and x, y on l, m. For example, chunk
256 × 256 × 16 with shard 1024 × 1024 × 256 becomes `--chunks 0,16,0,256,256 --shards 0,256,0,1024,1024`.

## Tests

`tests/model.test.mjs` checks the cost model, the code between `model:begin` and `model:end` in the
page. It needs only Node; CI runs Node 24:

```bash
node --test convert/zarr-chunk-advisor/tests/*.test.mjs
```

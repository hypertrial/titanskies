# Research Archive Storage

The pilot uses the ignored local research cache. Migrate only after acquisition and processing jobs have stopped, using the research CLI migration command. Preview the destination first, then execute the verified copy. The original remains in place after migration.

The destination must be an existing directory on a separate macOS volume with a UUID and enough free space to retain a 40 GiB reserve. The migration preserves a random marker and checks the volume UUID before switching the local configuration. A missing or substituted drive fails safety checks. The runner must check the configured root before opening any files and pause until the same drive returns.

Compaction only removes content-addressed environmental files that have completed unprotected results, have no protected or fire references, and still match their SHA-256. Records are marked evicted before removal so an interrupted operation can leave only extra bytes. Fire inputs and unprocessed, anomalous, sampled and control inputs remain protected.

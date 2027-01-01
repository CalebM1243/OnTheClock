# PC jobs waiting for the owner's computer

`deploy/home-setup.ps1` puts these into `data\jobs\queue`, in file name order, unless a
job with the same id is already there, has already run or was set aside (moved to
`data\jobs\superseded`, under the same file name). The jobs kept here are full-size
retrains of the pick model (the training drafts are only on the PC). None of them puts a
model on the server: that takes a request in `data\promote`, written only after a report
has been read.

Remove a file here once its report is in or something else has answered it. No job is
waiting now.

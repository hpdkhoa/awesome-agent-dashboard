// The ALARM box's clock tick (app.js): a worker's timer keeps its pace while hayaku is hidden; a page timer slows down.
setInterval(() => postMessage(Date.now()), 100);

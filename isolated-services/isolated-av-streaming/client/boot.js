const engine = (window.APP_CONFIG?.ENGINE || "mediasoup").toLowerCase();
console.log("Boot engine:", engine);

if (engine === "chime") {
  const mod = await import("./client.chime.js");
  mod.startChimeClient();
} else {
  const mod = await import("./client.mediasoup.js");
  mod.startMediasoupClient();
}

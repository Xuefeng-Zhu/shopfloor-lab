"use strict";

const poster = document.querySelector(".video-poster");
poster.addEventListener("click", event => {
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  const player = document.createElement("iframe");
  player.src = "https://www.youtube.com/embed/HmjLU9zRpmc?autoplay=1";
  player.title = "Shopfloor Lab Toggle Wars demo";
  player.allow = "autoplay; encrypted-media; picture-in-picture; web-share";
  player.allowFullscreen = true;
  player.referrerPolicy = "strict-origin-when-cross-origin";
  poster.replaceWith(player);
  player.focus();
});

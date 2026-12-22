<?xml version="1.0" encoding="UTF-8"?>
<!-- Makes feed.xml readable when someone opens it in a browser. Feed readers ignore this file. -->
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform" xmlns:atom="http://www.w3.org/2005/Atom">
  <xsl:output method="html" encoding="UTF-8" indent="yes"/>
  <xsl:template match="/rss/channel">
    <html lang="en">
      <head>
        <meta charset="utf-8"/>
        <meta name="viewport" content="width=device-width, initial-scale=1"/>
        <title><xsl:value-of select="title"/> (RSS feed)</title>
        <link rel="stylesheet" href="/assets/style.css"/>
      </head>
      <body>
        <header class="top"><div class="in">
          <a class="brand" href="/">✿ shreshtha modi</a>
          <nav class="nav"><a href="/">Home</a><a href="/research.html">Research</a><a href="/writing.html">Writing</a><a href="/reading.html">Reading</a><a href="/cv.html">CV</a></nav>
        </div></header>
        <main class="page">
          <div class="page-title"><h1><span class="hl">RSS feed</span></h1>
            <p><xsl:value-of select="description"/> Copy this page's address into a feed reader (Feedly, Inoreader, NetNewsWire, Thunderbird) to get new entries as they come out.</p></div>
          <section class="win"><div class="tb"><span class="box"></span><h2><xsl:value-of select="substring-after(atom:link/@href, '.io/')"/></h2></div>
            <div class="body">
              <xsl:for-each select="item">
                <div class="post" style="padding:12px 0">
                  <span class="lbl"><xsl:value-of select="substring(pubDate, 6, 11)"/></span>
                  <span><a class="t" href="{link}"><xsl:value-of select="title"/></a><span class="src"><xsl:value-of select="source"/></span></span>
                </div>
              </xsl:for-each>
            </div>
          </section>
        </main>
      </body>
    </html>
  </xsl:template>
</xsl:stylesheet>

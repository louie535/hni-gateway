#!/usr/bin/env python3
import asyncio
import sys
import config
async def radio(message):
    from meshcore import MeshCore
    mc = await MeshCore.create_serial(config.MESHCORE_PORT)
    if mc is None:
        raise RuntimeError("MeshCore connection failed")
    try:
        ch = await mc.commands.get_channel(config.CHANNEL)
        if not ch or ch.type.name != "CHANNEL_INFO" or ch.payload.get("channel_name") != config.CHANNEL_NAME:
            raise RuntimeError("Configured channel verification failed")
        if message is not None:
            result = await mc.commands.send_chan_msg(config.CHANNEL,message)
            if result is None or result.type.name not in ("MSG_OK","OK","MSG_SENT"):
                raise RuntimeError("Radio did not confirm acceptance")
        print("MeshCore radio accepted packet" if message is not None else "configured channel verified",flush=True)
    finally:
        await mc.disconnect()
if __name__ == "__main__":
    if len(sys.argv)==3 and sys.argv[1]=="--radio-send":
        asyncio.run(radio(sys.argv[2]))
    elif sys.argv[1:]==["--radio-check"]:
        asyncio.run(radio(None))
    else:
        from sender import main
        main("meshcore")

#!/usr/bin/env python
# -*- coding: utf-8 -*-
#
# Copyright 2026 Brandon Bailey.
#
# SPDX-License-Identifier: GPL-3.0-or-later
#


from time import time

from gnuradio import gr
import pmt
import struct
import threading
import zlib


def mac_to_bytes(mac):
    parts = mac.split(":")
    if len(parts) != 6:
        raise ValueError(f"Invalid MAC address '{mac}'")
    return bytes(int(x, 16) for x in parts)


def append_fcs(frame: bytes) -> bytes:
    crc = zlib.crc32(frame) & 0xffffffff
    return frame + struct.pack("<I", crc)


# generates beacon or data frames at a set interval (100TU), and sends them out as messages.
# data frames wouldn't be able to be seen by a receiver (since they aren't a part of any connection I think)
# but they would show up in wirehsark or the gnuradio receiver.
class GenerateFramePulse(gr.basic_block):
    def __init__(self,
                 intervalMs=102.4,
                 destMac="ff:ff:ff:ff:ff:ff",
                 srcMac="02:11:22:33:44:55",
                 bssidMac="02:11:22:33:44:55",
                 ssid="test",
                 channel=6,
                 frameType="beacon",
                 dataPayload="hello",
                 dataSubtype=0,
                 dataProtected=False,
                 dataEthertype=0x0800):

        gr.basic_block.__init__(
            self,
            name="GenerateFramePulse",
            in_sig=[],
            out_sig=[]
        )

        # frame header fields
        self.intervalMs = intervalMs
        self.destMac = destMac
        self.srcMac = srcMac
        self.bssidMac = bssidMac
        self.ssid = ssid
        self.channel = channel
        self.frameType = frameType
        self.dataPayload = dataPayload

        # everything after this is more or less unimportant, just filler for data frame mode
        self.dataSubtype = dataSubtype
        self.dataProtected = dataProtected
        self.dataEthertype = dataEthertype
        self.seq_num = 0

        self.message_port_register_out(pmt.intern("phy_out"))

        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread.is_alive():
            self.thread.join(timeout=1.0)
        return True

    # generate and send a frame every intervalMs milliseconds
    def _run_loop(self):
        while not self.stop_event.is_set():
            frame_type = str(self.frameType).strip().lower()
            if frame_type == "beacon":
                frame = self.construct_beacon_frame()
            elif frame_type == "data":
                frame = self.construct_data_frame()
            else:
                raise ValueError(
                    "frameType must be 'beacon' or 'data', "
                    f"got '{self.frameType}'."
                )

            payload = pmt.init_u8vector(len(frame), list(frame))
            meta = pmt.make_dict()
            meta = pmt.dict_add(meta, pmt.intern("crc_included"), pmt.PMT_T)
            msg = pmt.cons(meta, payload)

            self.message_port_pub(pmt.intern("phy_out"), msg)

            self.stop_event.wait(timeout=self.intervalMs / 1000.0)

    def work(self, input_items, output_items):
        return 0

    def _next_seq_ctrl(self):
        self.seq_num = (self.seq_num + 1) & 0x0FFF
        return struct.pack("<H", self.seq_num << 4)

    def construct_beacon_frame(self):
        dest = mac_to_bytes(self.destMac)
        src = mac_to_bytes(self.srcMac)
        bssid = mac_to_bytes(self.bssidMac)

        # 802.11 management beacon header
        frame_control = b"\x80\x00"
        duration = b"\x00\x00"
        seq_ctrl = self._next_seq_ctrl()

        header = (
            frame_control +
            duration +
            dest +
            src +
            bssid +
            seq_ctrl
        )

        # Fixed beacon parameters
        timestamp = struct.pack("<Q", int(time() * 1e6)) 
        beacon_interval_tu = max(1, int(round(self.intervalMs / 1.024)))
        beacon_interval = struct.pack("<H", min(beacon_interval_tu, 0xFFFF))
        capability_info = struct.pack("<H", 0x0401) 

        fixed_params = timestamp + beacon_interval + capability_info

        ssid_bytes = self.ssid.encode("utf-8")

        # Tagged parameters
        ssid_tag = (
            b"\x00" +
            bytes([len(ssid_bytes)]) +
            ssid_bytes
        )

        # should be valid, maybe receivers would refuse if not set correctly
        supported_rates = (
            b"\x01" +
            b"\x08" +
            bytes([
                0x82,  # 1 Mbps basic
                0x84,  # 2 Mbps basic
                0x8b,  # 5.5 Mbps basic
                0x96,  # 11 Mbps basic
                0x0c,  # 6 Mbps
                0x12,  # 9 Mbps
                0x18,  # 12 Mbps
                0x24,  # 18 Mbps
            ])
        )

        ds_parameter_set = (
            b"\x03" +
            b"\x01" +
            bytes([int(self.channel)])
        )

        # TIM tag, should be valid... 
        tim_tag = (
            b"\x05"  # Tag: TIM
            b"\x04"  # Length: 4
            b"\x00"  # DTIM count
            b"\x01"  # DTIM period
            b"\x00"  # Bitmap control
            b"\x00"  # Partial virtual bitmap
        )

        mac_frame = (
            header +
            fixed_params +
            ssid_tag +
            supported_rates +
            ds_parameter_set +
            tim_tag
        )

        # Append FCS so receivers accept the frame
        return append_fcs(mac_frame)

    def construct_data_frame(self):
        """Construct a basic 802.11 data frame."""
        dest = mac_to_bytes(self.destMac)
        src = mac_to_bytes(self.srcMac)
        bssid = mac_to_bytes(self.bssidMac)

        subtype = int(self.dataSubtype) & 0x0F
        protected = bool(self.dataProtected)

        frame_control_0 = (subtype << 4) | 0x08
        frame_control_1 = 0x00
        if protected:
            frame_control_1 |= 0x40

        frame_control = bytes([frame_control_0, frame_control_1])
        duration = b"\x00\x00"
        addr1, addr2, addr3 = dest, src, bssid

        seq_ctrl = self._next_seq_ctrl()

        header = frame_control + duration + addr1 + addr2 + addr3 + seq_ctrl

        if isinstance(self.dataPayload, bytes):
            payload_body = self.dataPayload
        else:
            payload_body = str(self.dataPayload).encode("utf-8")

        payload = payload_body

        return append_fcs(header + payload)
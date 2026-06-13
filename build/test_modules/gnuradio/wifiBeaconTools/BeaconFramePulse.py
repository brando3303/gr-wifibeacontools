#!/usr/bin/env python
# -*- coding: utf-8 -*-
#
# Copyright 2026 Brandon Bailey.
#
# SPDX-License-Identifier: GPL-3.0-or-later
#


from time import sleep, time

import numpy
from gnuradio import gr
import pmt
import struct
import threading
import zlib

def mac_to_bytes(mac):
    return bytes(int(x, 16) for x in mac.split(":"))

def append_fcs(frame: bytes) -> bytes:
    crc = zlib.crc32(frame) & 0xffffffff
    return frame + struct.pack("<I", crc)


class BeaconFramePulse(gr.basic_block):
    def __init__(self, 
                 intervalMs=102.4, 
                 destMac="ff:ff:ff:ff:ff:ff",
                 srcMac="02:11:22:33:44:55",
                 bssidMac="02:11:22:33:44:55",
                 ssid="test",
                 channel=6):

        gr.basic_block.__init__(
            self,
            name="BeaconFramePulse",
            in_sig=[],
            out_sig=[]
        )

        self.intervalMs = intervalMs
        self.destMac = destMac
        self.srcMac = srcMac
        self.bssidMac = bssidMac
        self.ssid = ssid
        self.channel = channel
        self.seq_num = 0

        self.message_port_register_out(pmt.intern("phy_out"))

        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        return True

    def _run_loop(self):
        while not self.stop_event.is_set():
            frame = self.construct_beacon_frame()
            payload = pmt.init_u8vector(len(frame), list(frame))
            meta = pmt.make_dict()
            meta = pmt.dict_add(meta, pmt.intern("crc_included"), pmt.PMT_T)
            msg = pmt.cons(meta, payload)

            self.message_port_pub(pmt.intern("phy_out"), msg)

            self.stop_event.wait(timeout=self.intervalMs / 1000.0)

    def work(self, input_items, output_items):
        return 0

    def construct_beacon_frame(self):
        dest = mac_to_bytes(self.destMac)
        src = mac_to_bytes(self.srcMac)
        bssid = mac_to_bytes(self.bssidMac)

        # 802.11 management beacon header
        frame_control = b"\x80\x00"
        duration = b"\x00\x00"

        # Increment sequence number; bits [15:4] = seq num, bits [3:0] = fragment (0)
        self.seq_num = (self.seq_num + 1) & 0x0FFF
        seq_ctrl = struct.pack("<H", self.seq_num << 4)

        header = (
            frame_control +
            duration +
            dest +
            src +
            bssid +
            seq_ctrl
        )

        # Fixed beacon parameters
        timestamp = struct.pack("<Q", int(time() * 1e6))  # in microseconds
        beacon_interval = struct.pack("<H", int(self.intervalMs / 1.024))  # in TUs
        capability_info = struct.pack("<H", 0x0401)  # ESS + short slot time

        fixed_params = timestamp + beacon_interval + capability_info

        ssid_bytes = self.ssid.encode("utf-8")

        # Tagged parameters
        ssid_tag = (
            b"\x00" +
            bytes([len(ssid_bytes)]) +
            ssid_bytes
        )

        supported_rates = (
            b"\x01" +
            b"\x08" +
            bytes([
                0x82,
                0x84,
                0x8b,
                0x96,   
                0x0c,  
                0x12,  
                0x18,  
                0x24,  
            ])
        )

        ds_parameter_set = (
            b"\x03" +
            b"\x01" +
            bytes([self.channel])
        )

        # TIM 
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
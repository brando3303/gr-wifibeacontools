find_package(PkgConfig)

PKG_CHECK_MODULES(PC_GR_WIFIBEACONTOOLS gnuradio-wifiBeaconTools)

FIND_PATH(
    GR_WIFIBEACONTOOLS_INCLUDE_DIRS
    NAMES gnuradio/wifiBeaconTools/api.h
    HINTS $ENV{WIFIBEACONTOOLS_DIR}/include
        ${PC_WIFIBEACONTOOLS_INCLUDEDIR}
    PATHS ${CMAKE_INSTALL_PREFIX}/include
          /usr/local/include
          /usr/include
)

FIND_LIBRARY(
    GR_WIFIBEACONTOOLS_LIBRARIES
    NAMES gnuradio-wifiBeaconTools
    HINTS $ENV{WIFIBEACONTOOLS_DIR}/lib
        ${PC_WIFIBEACONTOOLS_LIBDIR}
    PATHS ${CMAKE_INSTALL_PREFIX}/lib
          ${CMAKE_INSTALL_PREFIX}/lib64
          /usr/local/lib
          /usr/local/lib64
          /usr/lib
          /usr/lib64
          )

include("${CMAKE_CURRENT_LIST_DIR}/gnuradio-wifiBeaconToolsTarget.cmake")

INCLUDE(FindPackageHandleStandardArgs)
FIND_PACKAGE_HANDLE_STANDARD_ARGS(GR_WIFIBEACONTOOLS DEFAULT_MSG GR_WIFIBEACONTOOLS_LIBRARIES GR_WIFIBEACONTOOLS_INCLUDE_DIRS)
MARK_AS_ADVANCED(GR_WIFIBEACONTOOLS_LIBRARIES GR_WIFIBEACONTOOLS_INCLUDE_DIRS)
